from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.discharge.models import DischargeApprovalStatus


class DischargeCreate(BaseModel):
    visit_id: UUID
    approved_instructions: str = Field(min_length=3, max_length=4000)
    source_language: str = Field(default="en", min_length=2, max_length=10)


class DischargeApprovalRequest(BaseModel):
    approval_status: DischargeApprovalStatus
    approved_instructions: str | None = Field(default=None, min_length=3, max_length=4000)
    approved_translations: dict[str, str] | None = None


class DischargeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    visit_id: UUID
    discharged_at: datetime | None
    approved_instructions: str
    source_language: str
    approved_translations_json: dict[str, str]
    approval_status: DischargeApprovalStatus
    approved_by_staff_id: UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class LocalizedDischargeRead(BaseModel):
    discharge_id: UUID
    visit_id: UUID
    approval_status: DischargeApprovalStatus
    is_clinically_approved: bool
    source_language: str
    requested_language: str
    translation_approved: bool
    instructions_text: str
    clinical_notice: str | None = None
    discharged_at: datetime | None = None
    approved_at: datetime | None = None
