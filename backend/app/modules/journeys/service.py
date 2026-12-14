from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.followups.models import FollowUp, FollowUpStatus
from app.modules.journeys.models import (
    JourneyEvent,
    JourneyStage,
    JourneyStatus,
    JourneyTriggerSource,
    PatientJourney,
)
from app.modules.journeys.schemas import (
    JourneyEventRead,
    JourneyHistoryEntry,
    JourneyOverrideRequest,
    PatientJourneyCreate,
    PatientJourneyRead,
)
from app.modules.journeys.state_machine import (
    validate_interrupt,
    validate_resume,
    validate_stage_transition,
)
from app.modules.patients.service import PatientService
from app.modules.visits.models import Visit


class JourneyService:
    """Authoritative backend coordinator for patient journey state transitions and audit history."""

    @staticmethod
    def _append_event(
        db: Session,
        *,
        journey: PatientJourney,
        from_stage: JourneyStage | None,
        to_stage: JourneyStage,
        from_status: JourneyStatus | None,
        to_status: JourneyStatus,
        event_type: str,
        trigger_source: JourneyTriggerSource,
        actor: User | None,
        notes: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JourneyEvent:
        event = JourneyEvent(
            journey_id=journey.id,
            from_stage=from_stage,
            to_stage=to_stage,
            from_status=from_status,
            to_status=to_status,
            event_type=event_type,
            trigger_source=trigger_source,
            actor_user_id=actor.id if actor else None,
            actor_role=actor.role.value if actor else None,
            notes=notes,
            metadata_json=metadata or {},
        )
        db.add(event)
        return event

    @staticmethod
    def create_journey(
        db: Session, *, actor: User, payload: PatientJourneyCreate
    ) -> PatientJourney:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=payload.patient_id
        )
        journey = PatientJourney(
            patient_id=patient.id,
            current_stage=JourneyStage.ENQUIRY,
            status=JourneyStatus.ACTIVE,
            preferred_language=payload.preferred_language.lower(),
        )
        db.add(journey)
        db.flush()

        trigger = (
            JourneyTriggerSource.PATIENT_ACTION
            if actor.role == UserRole.PATIENT
            else JourneyTriggerSource.STAFF_ACTION
        )
        JourneyService._append_event(
            db,
            journey=journey,
            from_stage=None,
            to_stage=JourneyStage.ENQUIRY,
            from_status=None,
            to_status=JourneyStatus.ACTIVE,
            event_type="journey_created",
            trigger_source=trigger,
            actor=actor,
            notes="Patient journey initiated at ENQUIRY stage.",
        )
        db.commit()
        db.refresh(journey)
        return journey

    @staticmethod
    def get_for_actor(db: Session, *, journey_id: UUID, actor: User) -> PatientJourney:
        journey = db.get(PatientJourney, journey_id)
        if journey is None:
            raise NotFoundError("Patient journey not found.")
        if actor.role == UserRole.PATIENT:
            patient = PatientService.get_for_user(db, user_id=actor.id)
            if journey.patient_id != patient.id:
                raise ForbiddenError("You do not have permission to access this journey.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")
        return journey

    @staticmethod
    def get_current_journey(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> PatientJourney:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=patient_id
        )
        journey = db.scalar(
            select(PatientJourney)
            .where(
                PatientJourney.patient_id == patient.id,
                PatientJourney.status.in_(
                    [JourneyStatus.ACTIVE, JourneyStatus.INTERRUPTED, JourneyStatus.ON_HOLD]
                ),
            )
            .order_by(PatientJourney.created_at.desc())
        )
        if journey is None:
            raise NotFoundError("No active or resumable journey found for this patient.")
        return journey

    @staticmethod
    def list_events_for_actor(
        db: Session, *, journey_id: UUID, actor: User
    ) -> list[JourneyEvent]:
        journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
        return list(
            db.scalars(
                select(JourneyEvent)
                .where(JourneyEvent.journey_id == journey.id)
                .order_by(JourneyEvent.created_at.asc())
            ).all()
        )

    @staticmethod
    def get_journey_history(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[JourneyHistoryEntry]:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=patient_id
        )
        journeys = list(
            db.scalars(
                select(PatientJourney)
                .where(PatientJourney.patient_id == patient.id)
                .order_by(PatientJourney.created_at.desc())
            ).all()
        )
        history: list[JourneyHistoryEntry] = []
        for journey in journeys:
            events = list(
                db.scalars(
                    select(JourneyEvent)
                    .where(JourneyEvent.journey_id == journey.id)
                    .order_by(JourneyEvent.created_at.asc())
                ).all()
            )
            history.append(
                JourneyHistoryEntry(
                    journey=PatientJourneyRead.model_validate(journey),
                    events=[JourneyEventRead.model_validate(e) for e in events],
                )
            )
        return history

    @staticmethod
    def record_audit_event(
        db: Session,
        *,
        journey: PatientJourney,
        event_type: str,
        trigger_source: JourneyTriggerSource,
        actor: User | None,
        notes: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> JourneyEvent:
        """Append an audit event without changing stage or status."""
        return JourneyService._append_event(
            db,
            journey=journey,
            from_stage=journey.current_stage,
            to_stage=journey.current_stage,
            from_status=journey.status,
            to_status=journey.status,
            event_type=event_type,
            trigger_source=trigger_source,
            actor=actor,
            notes=notes,
            metadata=metadata,
        )

    @staticmethod
    def transition_stage(
        db: Session,
        *,
        journey: PatientJourney,
        target_stage: JourneyStage,
        trigger_source: JourneyTriggerSource,
        actor: User | None,
        event_type: str,
        notes: str | None = None,
        metadata: dict[str, Any] | None = None,
        allow_override: bool = False,
    ) -> JourneyEvent:
        """Validate and perform a state transition inside the caller's DB transaction."""
        validate_stage_transition(
            current_stage=journey.current_stage,
            current_status=journey.status,
            target_stage=target_stage,
            allow_override=allow_override,
        )

        if target_stage == JourneyStage.COMPLETED and not allow_override:
            visit_ids = list(
                db.scalars(select(Visit.id).where(Visit.journey_id == journey.id)).all()
            )
            if visit_ids:
                open_follow_up = db.scalar(
                    select(FollowUp.id).where(
                        FollowUp.visit_id.in_(visit_ids),
                        FollowUp.status == FollowUpStatus.SCHEDULED,
                    )
                )
                if open_follow_up is not None:
                    raise ValidationDomainError(
                        "Cannot complete journey while follow-up tasks remain scheduled."
                    )

        prev_stage = journey.current_stage
        prev_status = journey.status
        journey.current_stage = target_stage
        if target_stage == JourneyStage.COMPLETED:
            journey.status = JourneyStatus.COMPLETED
            journey.completed_at = utc_now()

        return JourneyService._append_event(
            db,
            journey=journey,
            from_stage=prev_stage,
            to_stage=journey.current_stage,
            from_status=prev_status,
            to_status=journey.status,
            event_type=event_type,
            trigger_source=trigger_source,
            actor=actor,
            notes=notes,
            metadata=metadata,
        )

    @staticmethod
    def interrupt_journey(
        db: Session, *, journey_id: UUID, actor: User, reason: str
    ) -> PatientJourney:
        journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
        validate_interrupt(journey.status)

        prev_status = journey.status
        journey.status = JourneyStatus.INTERRUPTED
        journey.interruption_reason = reason.strip()

        trigger = (
            JourneyTriggerSource.PATIENT_ACTION
            if actor.role == UserRole.PATIENT
            else JourneyTriggerSource.STAFF_ACTION
        )
        JourneyService._append_event(
            db,
            journey=journey,
            from_stage=journey.current_stage,
            to_stage=journey.current_stage,
            from_status=prev_status,
            to_status=journey.status,
            event_type="journey_interrupted",
            trigger_source=trigger,
            actor=actor,
            notes=reason.strip(),
        )
        db.commit()
        db.refresh(journey)
        return journey

    @staticmethod
    def resume_journey(
        db: Session, *, journey_id: UUID, actor: User, notes: str | None = None
    ) -> PatientJourney:
        journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
        validate_resume(journey.status)

        prev_status = journey.status
        journey.status = JourneyStatus.ACTIVE
        journey.interruption_reason = None

        trigger = (
            JourneyTriggerSource.PATIENT_ACTION
            if actor.role == UserRole.PATIENT
            else JourneyTriggerSource.STAFF_ACTION
        )
        JourneyService._append_event(
            db,
            journey=journey,
            from_stage=journey.current_stage,
            to_stage=journey.current_stage,
            from_status=prev_status,
            to_status=journey.status,
            event_type="journey_resumed",
            trigger_source=trigger,
            actor=actor,
            notes=(notes or f"Journey resumed at stage {journey.current_stage.value}.").strip(),
        )
        db.commit()
        db.refresh(journey)
        return journey

    @staticmethod
    def complete_journey(
        db: Session, *, journey_id: UUID, actor: User, notes: str | None = None
    ) -> PatientJourney:
        journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
        trigger = (
            JourneyTriggerSource.PATIENT_ACTION
            if actor.role == UserRole.PATIENT
            else JourneyTriggerSource.STAFF_ACTION
        )
        JourneyService.transition_stage(
            db,
            journey=journey,
            target_stage=JourneyStage.COMPLETED,
            trigger_source=trigger,
            actor=actor,
            event_type="journey_completed",
            notes=notes or "All required journey tasks finished; journey marked COMPLETED.",
        )
        db.commit()
        db.refresh(journey)
        return journey

    @staticmethod
    def staff_override(
        db: Session,
        *,
        journey_id: UUID,
        staff_user: User,
        payload: JourneyOverrideRequest,
    ) -> PatientJourney:
        journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=staff_user)
        prev_stage = journey.current_stage
        prev_status = journey.status

        journey.current_stage = payload.target_stage
        if payload.target_status is not None:
            journey.status = payload.target_status
        elif payload.target_stage == JourneyStage.COMPLETED:
            journey.status = JourneyStatus.COMPLETED
        elif journey.status == JourneyStatus.COMPLETED:
            journey.status = JourneyStatus.ACTIVE

        if journey.status == JourneyStatus.COMPLETED:
            journey.completed_at = utc_now()
        else:
            journey.completed_at = None

        JourneyService._append_event(
            db,
            journey=journey,
            from_stage=prev_stage,
            to_stage=journey.current_stage,
            from_status=prev_status,
            to_status=journey.status,
            event_type="staff_override",
            trigger_source=JourneyTriggerSource.STAFF_OVERRIDE,
            actor=staff_user,
            notes=payload.reason.strip(),
            metadata={"override": True},
        )
        db.commit()
        db.refresh(journey)
        return journey
