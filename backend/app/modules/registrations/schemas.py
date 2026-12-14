from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.registrations.models import VerificationStatus


class RegistrationCreate(BaseModel):
    patient_id: UUID | None = None
    journey_id: UUID | None = None
    submitted_info: dict[str, Any] = Field(default_factory=dict)


class RegistrationVerifyRequest(BaseModel):
    verification_status: VerificationStatus
    rejection_reason: str | None = Field(default=None, max_length=500)


class RegistrationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    journey_id: UUID | None
    submitted_info: dict[str, Any]
    verification_status: VerificationStatus
    verified_by_staff_id: UUID | None
    verified_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime
