from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice, InvoiceStatus, Payment, PaymentMethod
from app.modules.billing.schemas import (
    InvoiceCreate,
    InvoiceItem,
    InvoicePatientRead,
    InvoiceStaffRead,
    PaymentCreate,
    PaymentRead,
)
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService

BILLING_ACTORS = (UserRole.BILLING, UserRole.ADMIN)


def patient_view(inv: Invoice) -> InvoicePatientRead:
    return InvoicePatientRead(
        id=inv.id,
        visit_id=inv.visit_id,
        appointment_id=inv.appointment_id,
        items=[InvoiceItem(**i) for i in inv.items],
        total=inv.total,
        insurance_covered=inv.insurance_covered,
        patient_due=inv.patient_due,
        status=inv.status,
        due_date=inv.due_date,
        created_at=inv.created_at,
        payments=[
            PaymentRead(
                id=p.id,
                amount=p.amount,
                method=p.method,
                reference=p.reference,
                recorded_at=p.recorded_at,
            )
            for p in inv.payments
        ],
    )


def staff_view(inv: Invoice) -> InvoiceStaffRead:
    return InvoiceStaffRead(
        **patient_view(inv).model_dump(),
        patient_id=inv.patient_id,
        patient_name=f"{inv.patient.first_name} {inv.patient.last_name}".strip(),
        note=inv.note,
    )


def _recompute(inv: Invoice) -> None:
    """Derive insurance share, patient balance and status from the recorded payments."""
    insurer_paid = sum(p.amount for p in inv.payments if p.method == PaymentMethod.INSURANCE)
    patient_paid = sum(p.amount for p in inv.payments if p.method != PaymentMethod.INSURANCE)
    inv.insurance_covered = min(inv.total, max(inv.insurance_covered, insurer_paid))
    inv.patient_due = max(0, inv.total - inv.insurance_covered - patient_paid)
    if inv.status == InvoiceStatus.WAIVED:
        return
    if inv.patient_due == 0:
        inv.status = InvoiceStatus.PAID
    elif patient_paid or insurer_paid:
        inv.status = InvoiceStatus.PARTIALLY_PAID
    else:
        inv.status = InvoiceStatus.UNPAID


class BillingService:
    @staticmethod
    def invoices_for_patient(
        db: Session, *, actor: User, patient_id: UUID | None = None
    ) -> list[InvoicePatientRead]:
        """A patient's own invoices, newest first (read-only for the assistant)."""
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
        elif actor.role in BILLING_ACTORS and patient_id is not None:
            patient = db.get(Patient, patient_id)
            if patient is None:
                raise NotFoundError("Patient profile not found.")
        else:
            raise ForbiddenError("Insufficient permissions.")
        rows = db.scalars(
            select(Invoice)
            .where(Invoice.patient_id == patient.id)
            .order_by(Invoice.created_at.desc())
        ).all()
        return [patient_view(i) for i in rows]

    @staticmethod
    def list_invoices(
        db: Session,
        *,
        actor: User,
        patient_id: UUID | None = None,
        status: InvoiceStatus | None = None,
    ) -> list[InvoiceStaffRead]:
        if actor.role not in BILLING_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        stmt = select(Invoice)
        if patient_id is not None:
            stmt = stmt.where(Invoice.patient_id == patient_id)
        if status is not None:
            stmt = stmt.where(Invoice.status == status)
        return [staff_view(i) for i in db.scalars(stmt.order_by(Invoice.created_at.desc()))]

    @staticmethod
    def create_invoice(db: Session, *, actor: User, payload: InvoiceCreate) -> InvoiceStaffRead:
        if actor.role not in BILLING_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        if db.get(Patient, payload.patient_id) is None:
            raise NotFoundError("Patient profile not found.")
        total = sum(i.amount for i in payload.items)
        if payload.insurance_covered > total:
            raise ValidationDomainError("Insurance cover cannot exceed the invoice total.")
        inv = Invoice(
            patient_id=payload.patient_id,
            visit_id=payload.visit_id,
            appointment_id=payload.appointment_id,
            items=[i.model_dump() for i in payload.items],
            total=total,
            insurance_covered=payload.insurance_covered,
            patient_due=total - payload.insurance_covered,
            due_date=payload.due_date,
            note=payload.note,
            created_by_user_id=actor.id,
        )
        _recompute(inv)  # a fully insured invoice starts paid
        db.add(inv)
        db.commit()
        db.refresh(inv)
        return staff_view(inv)

    @staticmethod
    def record_payment(
        db: Session, *, actor: User, invoice_id: UUID, payload: PaymentCreate
    ) -> InvoiceStaffRead:
        """Billing staff record a counter payment. There is no online payment in this phase."""
        if actor.role not in BILLING_ACTORS:
            raise ForbiddenError("Only billing staff can record payments.")
        inv = db.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.status in (InvoiceStatus.PAID, InvoiceStatus.WAIVED):
            raise ValidationDomainError(f"This invoice is already {inv.status.value}.")
        if payload.method != PaymentMethod.INSURANCE and payload.amount > inv.patient_due:
            raise ValidationDomainError(f"Payment exceeds the amount due (INR {inv.patient_due}).")
        inv.payments.append(
            Payment(
                amount=payload.amount,
                method=payload.method,
                reference=payload.reference,
                recorded_by_user_id=actor.id,
            )
        )
        _recompute(inv)
        NotificationService.emit_for_patient(
            db,
            patient_id=inv.patient_id,
            notification_type=NotificationType.GENERAL,
            message=(
                f"Payment of INR {payload.amount} recorded. Balance due: INR {inv.patient_due}."
            ),
            deliver_immediately=True,
        )
        db.commit()
        db.refresh(inv)
        return staff_view(inv)

    @staticmethod
    def waive(db: Session, *, actor: User, invoice_id: UUID) -> InvoiceStaffRead:
        if actor.role not in BILLING_ACTORS:
            raise ForbiddenError("Insufficient permissions.")
        inv = db.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Invoice not found.")
        if inv.status == InvoiceStatus.PAID:
            raise ValidationDomainError("A paid invoice cannot be waived.")
        inv.status = InvoiceStatus.WAIVED
        inv.patient_due = 0
        db.commit()
        db.refresh(inv)
        return staff_view(inv)
