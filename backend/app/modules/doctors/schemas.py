from datetime import datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.departments.schemas import DepartmentCreate, DepartmentRead  # noqa: F401

CONSULTATION_MODES = ("in_person", "video", "phone")


def check_modes(value: list[str]) -> list[str]:
    bad = [m for m in value if m not in CONSULTATION_MODES]
    if bad:
        raise ValueError(f"consultation_modes must be a subset of {list(CONSULTATION_MODES)}")
    return list(dict.fromkeys(value))


class DoctorCreate(BaseModel):
    doctor_code: str = Field(min_length=3, max_length=32)
    user_id: UUID | None = None
    department_id: UUID
    full_name: str = Field(min_length=2, max_length=150)
    specialisation: str = Field(min_length=2, max_length=120)
    is_active: bool = True
    qualifications: str | None = Field(default=None, max_length=255)
    bio: str | None = None
    years_experience: int | None = Field(default=None, ge=0, le=70)
    languages: list[str] = Field(default_factory=list)
    conditions_treated: list[str] = Field(default_factory=list)
    consultation_modes: list[str] = Field(default_factory=list)
    consultation_fee: int | None = Field(default=None, ge=0)
    room: str | None = Field(default=None, max_length=120)

    _modes = field_validator("consultation_modes")(check_modes)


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
