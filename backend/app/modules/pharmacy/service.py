from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.modules.auth.models import User, UserRole
from app.modules.care.models import CareTask, CareTaskKind
from app.modules.care.schemas import CareTaskCreate, CareTaskPatientRead
from app.modules.care.service import CLOSED_STATUSES, CareService, doctor_profile
from app.modules.care.service import patient_view as care_patient_view
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService
from app.modules.pharmacy.models import Prescription, PrescriptionStatus
from app.modules.pharmacy.schemas import (
    PrescriptionCreate,
    PrescriptionItem,
    PrescriptionPatientRead,
    PrescriptionStaffRead,
    PrescriptionUpdate,
)

PHARMACY_ACTORS = (UserRole.PHARMACIST, UserRole.DOCTOR, UserRole.ADMIN)
_DOCTOR_STATUSES = {
    PrescriptionStatus.ISSUED,
    PrescriptionStatus.SENT_TO_PHARMACY,
    PrescriptionStatus.CANCELLED,
}


def patient_view(rx: Prescription) -> PrescriptionPatientRead:
    return PrescriptionPatientRead(
        id=rx.id,
        doctor_name=rx.doctor.full_name if rx.doctor else None,
        issued_at=rx.issued_at,
        status=rx.status,
        items=[PrescriptionItem(**i) for i in rx.items],
        pharmacy_note=rx.pharmacy_note,
        quote_total=rx.quote_total,
    )


def staff_view(rx: Prescription) -> PrescriptionStaffRead:
    return PrescriptionStaffRead(
        **patient_view(rx).model_dump(),
        patient_id=rx.patient_id,
        patient_name=f"{rx.patient.first_name} {rx.patient.last_name}".strip(),
        doctor_id=rx.doctor_id,
    )


class PharmacyService:
    @staticmethod
    def _rx_for_staff(db: Session, actor: User, rx_id: UUID) -> Prescription:
        if actor.role not in PHARMACY_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        rx = db.get(Prescription, rx_id)
        if rx is None:
            raise NotFoundError("Prescription not found.")
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None or rx.doctor_id != profile.id:
                raise ForbiddenError("You can only access prescriptions you issued.")
        return rx

    @staticmethod
    def for_patient(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[PrescriptionPatientRead]:
        """A patient's own prescriptions, newest first (read-only for the assistant)."""
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
        elif actor.role in PHARMACY_ACTORS and patient_id is not None:
            patient = db.get(Patient, patient_id)
            if patient is None:
                raise NotFoundError("Patient profile not found.")
        else:
            raise ForbiddenError("Insufficient permissions.")
        rows = db.scalars(
            select(Prescription)
            .where(Prescription.patient_id == patient.id)
            .order_by(Prescription.issued_at.desc())
        ).all()
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            rows = [r for r in rows if profile and r.doctor_id == profile.id]
        return [patient_view(r) for r in rows]

    @staticmethod
    def request_refill(
        db: Session, *, actor: User, prescription_id: UUID, message: str | None = None
    ) -> CareTaskPatientRead:
        """Patient asks for a refill. Creates (or returns the open) pharmacy task."""
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only patients can request a refill.")
        patient = PatientService.get_for_user(db, user_id=actor.id)
        rx = db.get(Prescription, prescription_id)
        if rx is None or rx.patient_id != patient.id:
            raise NotFoundError("Prescription not found.")
        if rx.status == PrescriptionStatus.CANCELLED:
            raise ValidationDomainError(
                "This prescription was cancelled; please contact your doctor."
            )
        drugs = ", ".join(i["drug"] for i in rx.items)
        open_task = db.scalar(
            select(CareTask).where(
                CareTask.patient_id == patient.id,
                CareTask.kind == CareTaskKind.REFILL,
                CareTask.related_id == rx.id,
                CareTask.status.notin_(CLOSED_STATUSES),
            )
        )
        if open_task is not None:  # idempotent: the assistant may retry
            return care_patient_view(open_task)
        created = CareService.create_task(
            db,
            actor=actor,
            payload=CareTaskCreate(
                kind=CareTaskKind.REFILL,
                subject=f"Refill request: {drugs}"[:200],
                message=message or f"Please refill my prescription ({drugs}).",
                related_id=rx.id,
            ),
        )
        assert isinstance(created, CareTaskPatientRead)
        return created

    @staticmethod
    def list_prescriptions(
        db: Session,
        *,
        actor: User,
        patient_id: UUID | None = None,
        status: PrescriptionStatus | None = None,
    ) -> list[PrescriptionStaffRead]:
        if actor.role not in PHARMACY_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        stmt = select(Prescription)
        if patient_id is not None:
            stmt = stmt.where(Prescription.patient_id == patient_id)
        if status is not None:
            stmt = stmt.where(Prescription.status == status)
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None:
                return []
            stmt = stmt.where(Prescription.doctor_id == profile.id)
        rows = db.scalars(stmt.order_by(Prescription.issued_at.desc())).all()
        return [staff_view(r) for r in rows]

    @staticmethod
    def create(db: Session, *, actor: User, payload: PrescriptionCreate) -> PrescriptionStaffRead:
        if actor.role != UserRole.DOCTOR:
            raise ForbiddenError("Only doctors can issue prescriptions.")
        profile = doctor_profile(db, actor)
        if profile is None:
            raise ForbiddenError("Your account is not linked to a doctor profile.")
        if db.get(Patient, payload.patient_id) is None:
            raise NotFoundError("Patient profile not found.")
        rx = Prescription(
            patient_id=payload.patient_id,
            doctor_id=profile.id,
            items=[i.model_dump() for i in payload.items],
        )
        db.add(rx)
        db.commit()
        db.refresh(rx)
        return staff_view(rx)

    @staticmethod
    def update(
        db: Session, *, actor: User, prescription_id: UUID, payload: PrescriptionUpdate
    ) -> PrescriptionStaffRead:
        rx = PharmacyService._rx_for_staff(db, actor, prescription_id)
        is_pharmacy = actor.role in (UserRole.PHARMACIST, UserRole.ADMIN)
        if payload.quote_total is not None and not is_pharmacy:
            raise ForbiddenError("Only the pharmacy can set a quote.")
        if (
            payload.status is not None
            and not is_pharmacy
            and payload.status not in _DOCTOR_STATUSES
        ):
            raise ForbiddenError("Doctors can only issue, send or cancel a prescription.")
        previous = rx.status
        if payload.status is not None:
            rx.status = payload.status
        if payload.pharmacy_note is not None:
            rx.pharmacy_note = payload.pharmacy_note
        if payload.quote_total is not None:
            rx.quote_total = payload.quote_total
        if rx.status == PrescriptionStatus.READY and previous != PrescriptionStatus.READY:
            quote = f" Estimated total: INR {rx.quote_total}." if rx.quote_total is not None else ""
            NotificationService.emit_for_patient(
                db,
                patient_id=rx.patient_id,
                notification_type=NotificationType.GENERAL,
                message=f"Your prescription is ready for pickup at the pharmacy.{quote}",
                deliver_immediately=True,
            )
        db.commit()
        db.refresh(rx)
        return staff_view(rx)
