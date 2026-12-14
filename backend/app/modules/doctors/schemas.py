from datetime import datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.departments.schemas import DepartmentCreate, DepartmentRead  # noqa: F401


class DoctorCreate(BaseModel):
    doctor_code: str = Field(min_length=3, max_length=32)
    user_id: UUID | None = None
    department_id: UUID
    full_name: str = Field(min_length=2, max_length=150)
    specialisation: str = Field(min_length=2, max_length=120)
    is_active: bool = True


class DoctorRead(DoctorCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime


class DoctorAvailabilityCreate(BaseModel):
    doctor_id: UUID
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(default=30, gt=0, le=240)
    is_available: bool = True

    @model_validator(mode="after")
    def validate_window(self) -> "DoctorAvailabilityCreate":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class DoctorAvailabilityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doctor_id: UUID
    day_of_week: int
    start_time: time
    end_time: time
    slot_duration_minutes: int
    is_available: bool
    created_at: datetime
    updated_at: datetime
