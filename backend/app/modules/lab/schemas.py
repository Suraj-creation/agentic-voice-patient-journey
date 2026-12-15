from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.lab.models import LabOrderStatus


class LabOrderCreate(BaseModel):
    patient_id: UUID
    test_name: str = Field(min_length=2, max_length=200)
    prep_instructions: str | None = None
    scheduled_at: datetime | None = None
    ordering_doctor_id: UUID | None = None  # doctors always order as themselves
    note: str | None = None


class LabOrderUpdate(BaseModel):
    status: LabOrderStatus | None = None
    scheduled_at: datetime | None = None
    prep_instructions: str | None = None
    note: str | None = None


class LabResultCreate(BaseModel):
    analyte: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
    reference_range: str | None = Field(default=None, max_length=64)
    flag: str | None = Field(default=None, max_length=16)


class LabResultsCreate(BaseModel):
    results: list[LabResultCreate] = Field(min_length=1, max_length=100)


class LabResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analyte: str
    value: str
    unit: str | None
    reference_range: str | None
    flag: str | None
    released_at: datetime | None


class LabOrderPatientRead(BaseModel):
    """Released results only; no staff note."""

    id: UUID
    test_name: str
    status: LabOrderStatus
    ordering_doctor_name: str | None
    prep_instructions: str | None
    scheduled_at: datetime | None
    released_at: datetime | None
    results: list[LabResultRead]


class LabOrderStaffRead(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    ordering_doctor_id: UUID | None
    ordering_doctor_name: str | None
    test_name: str
    prep_instructions: str | None
    status: LabOrderStatus
    scheduled_at: datetime | None
    note: str | None
    created_at: datetime
    results: list[LabResultRead]
