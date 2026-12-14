from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PatientBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    date_of_birth: date | None = None
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    address: str | None = Field(default=None, max_length=500)


class PatientCreate(PatientBase):
    patient_code: str | None = Field(default=None, min_length=3, max_length=32)
    user_id: UUID | None = None


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    date_of_birth: date | None = None
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=10)
    address: str | None = Field(default=None, max_length=500)


class PatientRead(PatientBase):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_code: str
    user_id: UUID | None
    created_at: datetime
    updated_at: datetime
