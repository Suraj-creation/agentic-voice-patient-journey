from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStage, JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.service import PatientService
from app.modules.registrations.models import Registration, VerificationStatus
from app.modules.registrations.schemas import RegistrationCreate, RegistrationVerifyRequest


class RegistrationService:
    """Domain service for patient pre-registration and policy-enforced staff verification."""

    @staticmethod
    def submit_registration(
        db: Session, *, actor: User, payload: RegistrationCreate
    ) -> Registration:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=payload.patient_id
        )
        journey: PatientJourney | None = None
        if payload.journey_id is not None:
            journey = JourneyService.get_for_actor(
                db, journey_id=payload.journey_id, actor=actor
            )
            if journey.patient_id != patient.id:
                raise ForbiddenError("Journey does not belong to the target patient.")

        reg = Registration(
            patient_id=patient.id,
            journey_id=journey.id if journey else None,
            submitted_info=payload.submitted_info,
            verification_status=VerificationStatus.PENDING,
        )
        db.add(reg)
        db.flush()

        # Policy: submitting logs an audit event; stage advances only after verification
        if journey is not None:
            trigger = (
                JourneyTriggerSource.PATIENT_ACTION
                if actor.role == UserRole.PATIENT
                else JourneyTriggerSource.STAFF_ACTION
            )
            JourneyService.record_audit_event(
                db,
                journey=journey,
                event_type="registration_submitted",
                trigger_source=trigger,
                actor=actor,
                notes="Registration submitted; awaiting staff verification.",
                metadata={"registration_id": str(reg.id)},
            )
        db.commit()
        db.refresh(reg)
        return reg

    @staticmethod
    def list_for_actor(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[Registration]:
        stmt = select(Registration)
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
            stmt = stmt.where(Registration.patient_id == patient.id)
        elif actor.role in STAFF_ROLES:
            if patient_id is not None:
                stmt = stmt.where(Registration.patient_id == patient_id)
        else:
            raise ForbiddenError("Insufficient permissions.")
        return list(db.scalars(stmt.order_by(Registration.created_at.desc())).all())

    @staticmethod
    def get_for_actor(
        db: Session, *, registration_id: UUID, actor: User
    ) -> Registration:
        reg = db.get(Registration, registration_id)
        if reg is None:
            raise NotFoundError("Registration not found.")
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if reg.patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to view this registration.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")
        return reg

    @staticmethod
    def verify_registration(
        db: Session,
        *,
        registration_id: UUID,
        staff_user: User,
        payload: RegistrationVerifyRequest,
    ) -> Registration:
        reg = db.get(Registration, registration_id)
        if reg is None:
            raise NotFoundError("Registration not found.")

        if payload.verification_status == VerificationStatus.PENDING:
            raise ValidationDomainError("Verification decision must be 'verified' or 'rejected'.")
        if (
            payload.verification_status == VerificationStatus.REJECTED
            and not (payload.rejection_reason and payload.rejection_reason.strip())
        ):
            raise ValidationDomainError(
                "A rejection_reason is required when rejecting registration."
            )

        reg.verification_status = payload.verification_status
        reg.verified_by_staff_id = staff_user.id
        reg.verified_at = utc_now()
        reg.rejection_reason = (
            payload.rejection_reason.strip()
            if payload.verification_status == VerificationStatus.REJECTED
            and payload.rejection_reason
            else None
        )

        if reg.journey_id is not None:
            journey = db.get(PatientJourney, reg.journey_id)
            if journey is not None:
                if payload.verification_status == VerificationStatus.VERIFIED:
                    if journey.current_stage in {JourneyStage.ENQUIRY, JourneyStage.APPOINTMENT}:
                        JourneyService.transition_stage(
                            db,
                            journey=journey,
                            target_stage=JourneyStage.REGISTRATION,
                            trigger_source=JourneyTriggerSource.STAFF_ACTION,
                            actor=staff_user,
                            event_type="registration_verified",
                            notes=(
                                "Registration verified by staff; journey advanced to REGISTRATION."
                            ),
                            metadata={"registration_id": str(reg.id)},
                        )
                    else:
                        JourneyService.record_audit_event(
                            db,
                            journey=journey,
                            event_type="registration_verified",
                            trigger_source=JourneyTriggerSource.STAFF_ACTION,
                            actor=staff_user,
                            notes="Registration verified by staff.",
                            metadata={"registration_id": str(reg.id)},
                        )
                else:
                    JourneyService.record_audit_event(
                        db,
                        journey=journey,
                        event_type="registration_rejected",
                        trigger_source=JourneyTriggerSource.STAFF_ACTION,
                        actor=staff_user,
                        notes=reg.rejection_reason,
                        metadata={"registration_id": str(reg.id)},
                    )

        reg_msg = (
            "Your hospital pre-registration has been verified by staff."
            if payload.verification_status == VerificationStatus.VERIFIED
            else f"Your registration requires attention: {reg.rejection_reason}"
        )
        NotificationService.emit_for_patient(
            db,
            patient_id=reg.patient_id,
            notification_type=NotificationType.REGISTRATION_UPDATE,
            message=reg_msg,
            deliver_immediately=True,
        )

        db.commit()
        db.refresh(reg)
        return reg
