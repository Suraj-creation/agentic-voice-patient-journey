from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.journeys.models import JourneyStage, JourneyStatus, JourneyTriggerSource


class PatientJourneyCreate(BaseModel):
    patient_id: UUID | None = None
    preferred_language: str = Field(default="en", min_length=2, max_length=10)


class JourneyInterruptRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class JourneyResumeRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=500)


class JourneyCompleteRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=500)


class JourneyOverrideRequest(BaseModel):
    target_stage: JourneyStage
    target_status: JourneyStatus | None = None
    reason: str = Field(min_length=5, max_length=500)


class JourneyEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    journey_id: UUID
    from_stage: JourneyStage | None
    to_stage: JourneyStage
    from_status: JourneyStatus | None
    to_status: JourneyStatus
    event_type: str
    trigger_source: JourneyTriggerSource
    actor_user_id: UUID | None
    actor_role: str | None
    notes: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


class PatientJourneyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    current_stage: JourneyStage
    status: JourneyStatus
    preferred_language: str
    interruption_reason: str | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JourneyHistoryEntry(BaseModel):
    journey: PatientJourneyRead
    events: list[JourneyEventRead]
