from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStage, JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService
from app.modules.patients.service import PatientService
from app.modules.registrations.models import Registration, VerificationStatus
from app.modules.visits.models import Visit, VisitStatus
from app.modules.visits.schemas import VisitCreate


class VisitService:
    """Domain service for patient check-in and hospital visits."""

    @staticmethod
    def check_in(db: Session, *, actor: User, payload: VisitCreate) -> Visit:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=payload.patient_id
        )

        appointment: Appointment | None = None
        if payload.appointment_id is not None:
            appointment = db.get(Appointment, payload.appointment_id)
            if appointment is None:
                raise NotFoundError("Appointment not found.")
            if appointment.patient_id != patient.id:
                raise ForbiddenError("Appointment does not belong to the target patient.")
            if appointment.status == AppointmentStatus.CANCELLED:
                raise ValidationDomainError("Cannot check in for a cancelled appointment.")
            existing_visit = db.scalar(
                select(Visit).where(Visit.appointment_id == appointment.id)
            )
            if existing_visit is not None:
                raise ConflictError("A visit already exists for this appointment.")
            appointment.status = AppointmentStatus.CHECKED_IN

        journey_id = payload.journey_id or (appointment.journey_id if appointment else None)
        journey: PatientJourney | None = None
        if journey_id is not None:
            journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
            if journey.patient_id != patient.id:
                raise ForbiddenError("Journey does not belong to the target patient.")
            # Policy: require a verified registration before advancing a tracked journey to VISIT
            verified_reg = db.scalar(
                select(Registration.id).where(
                    Registration.patient_id == patient.id,
                    Registration.verification_status == VerificationStatus.VERIFIED,
                )
            )
            if verified_reg is None:
                raise ValidationDomainError(
                    "Patient registration must be verified before hospital check-in."
                )

        doctor_id = payload.doctor_id or (appointment.doctor_id if appointment else None)

        visit = Visit(
            patient_id=patient.id,
            appointment_id=appointment.id if appointment else None,
            journey_id=journey.id if journey else None,
            doctor_id=doctor_id,
            check_in_at=utc_now(),
            status=VisitStatus.CHECKED_IN,
        )
        db.add(visit)
        db.flush()

        if journey is not None:
            trigger = (
                JourneyTriggerSource.PATIENT_ACTION
                if actor.role == UserRole.PATIENT
                else JourneyTriggerSource.STAFF_ACTION
            )
            JourneyService.transition_stage(
                db,
                journey=journey,
                target_stage=JourneyStage.VISIT,
                trigger_source=trigger,
                actor=actor,
                event_type="visit_checked_in",
                notes="Patient checked in; journey moved to VISIT stage.",
                metadata={"visit_id": str(visit.id)},
            )
        db.commit()
        db.refresh(visit)
        return visit

    @staticmethod
    def list_for_actor(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[Visit]:
        stmt = select(Visit)
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
            stmt = stmt.where(Visit.patient_id == patient.id)
        elif actor.role in STAFF_ROLES:
            if patient_id is not None:
                stmt = stmt.where(Visit.patient_id == patient_id)
        else:
            raise ForbiddenError("Insufficient permissions.")
        return list(db.scalars(stmt.order_by(Visit.check_in_at.desc())).all())

    @staticmethod
    def get_for_actor(db: Session, *, visit_id: UUID, actor: User) -> Visit:
        visit = db.get(Visit, visit_id)
        if visit is None:
            raise NotFoundError("Visit not found.")
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if visit.patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to access this visit.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")
        return visit
