from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.billing.models import InvoiceStatus, PaymentMethod


class InvoiceItem(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: int = Field(ge=0)  # INR


class InvoiceCreate(BaseModel):
    patient_id: UUID
    items: list[InvoiceItem] = Field(min_length=1, max_length=50)
    insurance_covered: int = Field(default=0, ge=0)
    due_date: date | None = None
    visit_id: UUID | None = None
    appointment_id: UUID | None = None
    note: str | None = None


class PaymentCreate(BaseModel):
    amount: int = Field(gt=0)
    method: PaymentMethod
    reference: str | None = Field(default=None, max_length=64)


class PaymentRead(BaseModel):
    id: UUID
    amount: int
    method: PaymentMethod
    reference: str | None
    recorded_at: datetime


class InvoicePatientRead(BaseModel):
    """No staff note and no staff identities."""

    id: UUID
    visit_id: UUID | None
    appointment_id: UUID | None
    items: list[InvoiceItem]
    total: int
    insurance_covered: int
    patient_due: int
    status: InvoiceStatus
    due_date: date | None
    created_at: datetime
    payments: list[PaymentRead]


class InvoiceStaffRead(InvoicePatientRead):
    patient_id: UUID
    patient_name: str
    note: str | None
