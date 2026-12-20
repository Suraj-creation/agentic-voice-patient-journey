from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.care.service import doctor_profile
from app.modules.doctors.models import Doctor
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.lab.schemas import (
    LabOrderCreate,
    LabOrderPatientRead,
    LabOrderStaffRead,
    LabOrderUpdate,
    LabResultRead,
    LabResultsCreate,
)
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService

LAB_STAFF = (UserRole.LAB_TECHNICIAN, UserRole.ADMIN)
LAB_ACTORS = (*LAB_STAFF, UserRole.DOCTOR)


def _released(order: LabOrder) -> list[LabResult]:
    return [r for r in order.results if r.released_at is not None]


def patient_view(order: LabOrder) -> LabOrderPatientRead:
    """Released results only; an order with nothing released is never shown to patients."""
    released = _released(order)
    return LabOrderPatientRead(
        id=order.id,
        test_name=order.test_name,
        status=order.status,
        ordering_doctor_name=order.ordering_doctor_name,
        prep_instructions=order.prep_instructions,
        scheduled_at=order.scheduled_at,
        released_at=max((r.released_at for r in released), default=None),
        results=[LabResultRead.model_validate(r) for r in released],
    )


def staff_view(order: LabOrder) -> LabOrderStaffRead:
    return LabOrderStaffRead(
        id=order.id,
        patient_id=order.patient_id,
        patient_name=f"{order.patient.first_name} {order.patient.last_name}".strip(),
        ordering_doctor_id=order.ordering_doctor_id,
        ordering_doctor_name=order.ordering_doctor_name,
        test_name=order.test_name,
        prep_instructions=order.prep_instructions,
        status=order.status,
        scheduled_at=order.scheduled_at,
        note=order.note,
        created_at=order.created_at,
        results=[LabResultRead.model_validate(r) for r in order.results],
    )


class LabService:
    @staticmethod
    def _order_for_staff(db: Session, actor: User, order_id: UUID) -> LabOrder:
        if actor.role not in LAB_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        order = db.get(LabOrder, order_id)
        if order is None:
            raise NotFoundError("Lab order not found.")
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None or order.ordering_doctor_id != profile.id:
                raise ForbiddenError("You can only access orders you placed.")
        return order

    @staticmethod
    def released_for_patient(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[LabOrderPatientRead]:
        """Orders with released results, newest first. Read-only; values are never interpreted."""
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
        elif actor.role in LAB_ACTORS and patient_id is not None:
            patient = db.get(Patient, patient_id)
            if patient is None:
                raise NotFoundError("Patient profile not found.")
        else:
            raise ForbiddenError("Insufficient permissions.")
        orders = db.scalars(
            select(LabOrder)
            .where(LabOrder.patient_id == patient.id, LabOrder.status == LabOrderStatus.RELEASED)
            .order_by(LabOrder.created_at.desc())
        ).all()
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            orders = [o for o in orders if profile and o.ordering_doctor_id == profile.id]
        return [patient_view(o) for o in orders if _released(o)]

    @staticmethod
    def pending_test_names(db: Session, *, actor: User) -> list[str]:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=None
        )
        return list(
            db.scalars(
                select(LabOrder.test_name)
                .where(
                    LabOrder.patient_id == patient.id, LabOrder.status != LabOrderStatus.RELEASED
                )
                .order_by(LabOrder.created_at.desc())
            )
        )

    @staticmethod
    def list_orders(
        db: Session,
        *,
        actor: User,
        patient_id: UUID | None = None,
        status: LabOrderStatus | None = None,
    ) -> list[LabOrderStaffRead]:
        if actor.role not in LAB_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        stmt = select(LabOrder)
        if patient_id is not None:
            stmt = stmt.where(LabOrder.patient_id == patient_id)
        if status is not None:
            stmt = stmt.where(LabOrder.status == status)
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None:
                return []
            stmt = stmt.where(LabOrder.ordering_doctor_id == profile.id)
        return [staff_view(o) for o in db.scalars(stmt.order_by(LabOrder.created_at.desc()))]

    @staticmethod
    def create_order(db: Session, *, actor: User, payload: LabOrderCreate) -> LabOrderStaffRead:
        if actor.role not in LAB_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        if db.get(Patient, payload.patient_id) is None:
            raise NotFoundError("Patient profile not found.")
        doctor_id = payload.ordering_doctor_id
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None:
                raise ForbiddenError("Your account is not linked to a doctor profile.")
            doctor_id = profile.id
        elif doctor_id is not None and db.get(Doctor, doctor_id) is None:
            raise NotFoundError("Doctor not found.")
        order = LabOrder(
            patient_id=payload.patient_id,
            ordering_doctor_id=doctor_id,
            test_name=payload.test_name.strip(),
            prep_instructions=payload.prep_instructions,
            scheduled_at=payload.scheduled_at,
            status=LabOrderStatus.SCHEDULED if payload.scheduled_at else LabOrderStatus.ORDERED,
            note=payload.note,
            created_by_user_id=actor.id,
        )
        db.add(order)
        db.commit()
        db.refresh(order)
        return staff_view(order)

    @staticmethod
    def update_order(
        db: Session, *, actor: User, order_id: UUID, payload: LabOrderUpdate
    ) -> LabOrderStaffRead:
        if actor.role not in LAB_STAFF:
            raise ForbiddenError("Only lab staff can update orders.")
        order = LabService._order_for_staff(db, actor, order_id)
        if order.status == LabOrderStatus.RELEASED:
            raise ValidationDomainError("A released order can no longer be changed.")
        if payload.status in (LabOrderStatus.RESULTED, LabOrderStatus.RELEASED):
            raise ValidationDomainError("Use the results and release endpoints for that status.")
        for field in payload.model_fields_set:
            setattr(order, field, getattr(payload, field))
        db.commit()
        db.refresh(order)
        return staff_view(order)

    @staticmethod
    def add_results(
        db: Session, *, actor: User, order_id: UUID, payload: LabResultsCreate
    ) -> LabOrderStaffRead:
        order = LabService._order_for_staff(db, actor, order_id)
        if order.status == LabOrderStatus.RELEASED:
            raise ValidationDomainError("Results are already released for this order.")
        start = len(order.results)
        for i, r in enumerate(payload.results):
            order.results.append(LabResult(sort_order=start + i, **r.model_dump()))
        order.status = LabOrderStatus.RESULTED
        db.commit()
        db.refresh(order)
        return staff_view(order)

    @staticmethod
    def release(db: Session, *, actor: User, order_id: UUID) -> LabOrderStaffRead:
        order = LabService._order_for_staff(db, actor, order_id)
        if order.status == LabOrderStatus.RELEASED:
            raise ValidationDomainError("This order is already released.")
        if not order.results:
            raise ValidationDomainError("There are no results to release.")
        now = utc_now()
        for r in order.results:
            r.released_at = now
            r.released_by_user_id = actor.id
        order.status = LabOrderStatus.RELEASED
        NotificationService.emit_for_patient(
            db,
            patient_id=order.patient_id,
            notification_type=NotificationType.GENERAL,
            message=f"Your {order.test_name} results are now available.",
            deliver_immediately=True,
        )
        db.commit()
        db.refresh(order)
        return staff_view(order)
