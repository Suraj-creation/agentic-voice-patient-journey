from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.care.models import (
    CareQueue,
    CareTaskKind,
    CareTaskPriority,
    CareTaskStatus,
    ConsultMode,
    MessageVisibility,
)


class CareTaskCreate(BaseModel):
    """Body for patients (own record) and, for kind=outbound, staff."""

    patient_id: UUID | None = None  # ignored for patients; required for staff outbound
    queue: CareQueue | None = None
    kind: CareTaskKind
    subject: str = Field(min_length=2, max_length=200)
    message: str = Field(min_length=1, max_length=4000)
    assigned_doctor_id: UUID | None = None
    consult_mode: ConsultMode | None = None
    preferred_time: datetime | None = None
    priority: CareTaskPriority = CareTaskPriority.ROUTINE
    related_id: UUID | None = None


class CareMessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    visibility: MessageVisibility = MessageVisibility.PATIENT  # ignored for patients


class CareTaskUpdate(BaseModel):
    status: CareTaskStatus | None = None
    scheduled_at: datetime | None = None
    assigned_user_id: UUID | None = None
    priority: CareTaskPriority | None = None
    meeting_url: str | None = Field(default=None, max_length=500)


class CareMessagePatientRead(BaseModel):
    """Patient-facing message: no visibility flag, internal messages are never included."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    author_role: str
    author_name: str | None
    body: str
    created_at: datetime
    read_by_patient_at: datetime | None


class CareMessageStaffRead(CareMessagePatientRead):
    visibility: MessageVisibility


class CareTaskPatientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    queue: CareQueue
    kind: CareTaskKind
    subject: str
    status: CareTaskStatus
    priority: CareTaskPriority
    assigned_doctor_id: UUID | None
    assigned_doctor_name: str | None = None
    consult_mode: ConsultMode | None
    preferred_time: datetime | None
    scheduled_at: datetime | None
    meeting_url: str | None
    created_at: datetime
    updated_at: datetime
    messages: list[CareMessagePatientRead]
    unread_count: int = 0


class CareTaskStaffRead(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    patient_code: str
    queue: CareQueue
    kind: CareTaskKind
    subject: str
    status: CareTaskStatus
    priority: CareTaskPriority
    assigned_doctor_id: UUID | None
    assigned_doctor_name: str | None
    assigned_user_id: UUID | None
    consult_mode: ConsultMode | None
    preferred_time: datetime | None
    scheduled_at: datetime | None
    meeting_url: str | None
    escalate_after: datetime
    related_id: UUID | None
    created_at: datetime
    updated_at: datetime
    messages: list[CareMessageStaffRead]


class UnreadMessage(BaseModel):
    task_id: UUID
    task_subject: str
    message_id: UUID
    author_role: str
    author_name: str | None
    body: str
    created_at: datetime
