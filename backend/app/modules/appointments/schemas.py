from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.hospital_time import as_utc
from app.modules.appointments.models import AppointmentStatus


class AvailableSlotRead(BaseModel):
    doctor_id: UUID
    doctor_name: str
    department_id: UUID
    scheduled_at: datetime
    duration_minutes: int


class AppointmentCreate(BaseModel):
    patient_id: UUID | None = None
    doctor_id: UUID
    journey_id: UUID | None = None
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, gt=0, le=240)
    reason_for_visit: str | None = Field(default=None, max_length=500)


class AppointmentCancelRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AppointmentRescheduleRequest(BaseModel):
    new_scheduled_at: datetime
    new_doctor_id: UUID | None = None
    reason_for_visit: str | None = Field(default=None, max_length=500)


class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    doctor_id: UUID
    journey_id: UUID | None
    scheduled_at: datetime
    duration_minutes: int
    status: AppointmentStatus
    reason_for_visit: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("scheduled_at")
    @classmethod
    def _scheduled_at_is_utc(cls, v: datetime) -> datetime:
        # SQLite drops tzinfo; never emit a naive instant (browsers would read it as local).
        return as_utc(v)
