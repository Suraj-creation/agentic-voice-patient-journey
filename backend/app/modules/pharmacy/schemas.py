from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.pharmacy.models import PrescriptionStatus


class PrescriptionItem(BaseModel):
    drug: str = Field(min_length=1, max_length=120)
    strength: str | None = Field(default=None, max_length=64)
    form: str | None = Field(default=None, max_length=64)
    dose: str | None = Field(default=None, max_length=64)
    frequency: str | None = Field(default=None, max_length=64)
    duration: str | None = Field(default=None, max_length=64)
    quantity: int | None = Field(default=None, ge=1, le=10000)


class PrescriptionCreate(BaseModel):
    patient_id: UUID
    items: list[PrescriptionItem] = Field(min_length=1, max_length=30)


class PrescriptionUpdate(BaseModel):
    status: PrescriptionStatus | None = None
    pharmacy_note: str | None = Field(default=None, max_length=1000)
    quote_total: int | None = Field(default=None, ge=0)  # INR, pharmacist only


class RefillRequest(BaseModel):
    message: str | None = Field(default=None, max_length=1000)


class PrescriptionPatientRead(BaseModel):
    id: UUID
    doctor_name: str | None
    issued_at: datetime
    status: PrescriptionStatus
    items: list[PrescriptionItem]
    pharmacy_note: str | None
    quote_total: int | None


class PrescriptionStaffRead(PrescriptionPatientRead):
    patient_id: UUID
    patient_name: str
    doctor_id: UUID | None
