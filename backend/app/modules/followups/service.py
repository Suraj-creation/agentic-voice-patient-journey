from datetime import datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.followups.models import FollowUp
from app.modules.followups.schemas import FollowUpCreate, FollowUpStatusUpdate
from app.modules.journeys.models import JourneyStage, JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.service import PatientService
from app.modules.visits.models import Visit


class FollowUpService:
    """Domain service for scheduling post-visit follow-ups and linked reminders."""

    @staticmethod
    def schedule_follow_up(
        db: Session, *, payload: FollowUpCreate, actor: User | None = None
    ) -> FollowUp:
        visit = db.get(Visit, payload.visit_id)
        if visit is None:
            raise NotFoundError("Visit not found.")
        if visit.patient_id != payload.patient_id:
            raise ValidationDomainError("Visit does not belong to the specified patient.")

        follow_up = FollowUp(
            patient_id=payload.patient_id,
            visit_id=visit.id,
            scheduled_date=payload.scheduled_date,
            status=payload.status,
            notes=payload.notes,
        )
        db.add(follow_up)
        db.flush()

        target_morning = datetime.combine(
            payload.scheduled_date, time(hour=9, minute=0), tzinfo=timezone.utc
        )
        reminder_at = max(utc_now(), target_morning - timedelta(hours=24))
        NotificationService.emit_for_patient(
            db,
            patient_id=payload.patient_id,
            follow_up_id=follow_up.id,
            notification_type=NotificationType.FOLLOW_UP_REMINDER,
            message=(
                payload.notes
                or f"Follow-up scheduled for {payload.scheduled_date.isoformat()}."
            ),
            scheduled_at=reminder_at,
            deliver_immediately=False,
        )

        if visit.journey_id is not None:
            journey = db.get(PatientJourney, visit.journey_id)
            if journey is not None:
                if journey.current_stage == JourneyStage.FOLLOW_UP:
                    JourneyService.record_audit_event(
                        db,
                        journey=journey,
                        event_type="follow_up_scheduled",
                        trigger_source=JourneyTriggerSource.STAFF_ACTION,
                        actor=actor,
                        notes=f"Follow-up scheduled for {payload.scheduled_date.isoformat()}.",
                        metadata={"follow_up_id": str(follow_up.id)},
                    )
                else:
                    JourneyService.transition_stage(
                        db,
                        journey=journey,
                        target_stage=JourneyStage.FOLLOW_UP,
                        trigger_source=JourneyTriggerSource.STAFF_ACTION,
                        actor=actor,
                        event_type="follow_up_scheduled",
                        notes=f"Follow-up scheduled for {payload.scheduled_date.isoformat()}.",
                        metadata={"follow_up_id": str(follow_up.id)},
                    )

        db.commit()
        db.refresh(follow_up)
        return follow_up

    @staticmethod
    def list_for_actor(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[FollowUp]:
        stmt = select(FollowUp)
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
            stmt = stmt.where(FollowUp.patient_id == patient.id)
        elif actor.role in STAFF_ROLES:
            if patient_id is not None:
                stmt = stmt.where(FollowUp.patient_id == patient_id)
        else:
            raise ForbiddenError("Insufficient permissions.")
        return list(db.scalars(stmt.order_by(FollowUp.scheduled_date.asc())).all())

    @staticmethod
    def update_status(
        db: Session, *, followup_id: UUID, actor: User, payload: FollowUpStatusUpdate
    ) -> FollowUp:
        follow_up = db.get(FollowUp, followup_id)
        if follow_up is None:
            raise NotFoundError("Follow-up record not found.")
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if follow_up.patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to update this follow-up.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")

        follow_up.status = payload.status
        if payload.notes is not None:
            follow_up.notes = payload.notes

        visit = db.get(Visit, follow_up.visit_id)
        if visit is not None and visit.journey_id is not None:
            journey = db.get(PatientJourney, visit.journey_id)
            if journey is not None:
                trigger = (
                    JourneyTriggerSource.PATIENT_ACTION
                    if actor.role == UserRole.PATIENT
                    else JourneyTriggerSource.STAFF_ACTION
                )
                JourneyService.record_audit_event(
                    db,
                    journey=journey,
                    event_type=f"follow_up_{payload.status.value}",
                    trigger_source=trigger,
                    actor=actor,
                    notes=f"Follow-up marked {payload.status.value}.",
                    metadata={"follow_up_id": str(follow_up.id)},
                )

        db.commit()
        db.refresh(follow_up)
        return follow_up
