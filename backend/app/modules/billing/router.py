from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import InvoiceStatus
from app.modules.billing.schemas import (
    InvoiceCreate,
    InvoicePatientRead,
    InvoiceStaffRead,
    PaymentCreate,
)
from app.modules.billing.service import BILLING_ACTORS, BillingService

router = APIRouter(prefix="/billing", tags=["Billing"])

Db = Annotated[Session, Depends(get_db)]
PatientUser = Annotated[User, Depends(require_roles(UserRole.PATIENT))]
BillingUser = Annotated[User, Depends(require_roles(*BILLING_ACTORS))]


@router.get("/invoices/mine", response_model=list[InvoicePatientRead])
def my_invoices(actor: PatientUser, db: Db) -> list[InvoicePatientRead]:
    return BillingService.invoices_for_patient(db, actor=actor)


@router.get("/invoices", response_model=list[InvoiceStaffRead])
def list_invoices(
    actor: BillingUser,
    db: Db,
    patient_id: UUID | None = None,
    inv_status: Annotated[InvoiceStatus | None, Query(alias="status")] = None,
) -> list[InvoiceStaffRead]:
    return BillingService.list_invoices(db, actor=actor, patient_id=patient_id, status=inv_status)


@router.post("/invoices", response_model=InvoiceStaffRead, status_code=status.HTTP_201_CREATED)
def create_invoice(payload: InvoiceCreate, actor: BillingUser, db: Db) -> InvoiceStaffRead:
    return BillingService.create_invoice(db, actor=actor, payload=payload)


@router.post(
    "/invoices/{invoice_id}/payments",
    response_model=InvoiceStaffRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a counter payment (billing staff only)",
)
def record_payment(
    invoice_id: UUID, payload: PaymentCreate, actor: BillingUser, db: Db
) -> InvoiceStaffRead:
    return BillingService.record_payment(db, actor=actor, invoice_id=invoice_id, payload=payload)


@router.post("/invoices/{invoice_id}/waive", response_model=InvoiceStaffRead)
def waive_invoice(invoice_id: UUID, actor: BillingUser, db: Db) -> InvoiceStaffRead:
    return BillingService.waive(db, actor=actor, invoice_id=invoice_id)
