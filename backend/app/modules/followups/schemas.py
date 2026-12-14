from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.followups.models import FollowUpStatus
from app.modules.notifications.schemas import NotificationCreate, NotificationRead  # noqa: F401


class FollowUpCreate(BaseModel):
    patient_id: UUID
    visit_id: UUID
    scheduled_date: date
    status: FollowUpStatus = FollowUpStatus.SCHEDULED
    notes: str | None = Field(default=None, max_length=500)


class FollowUpStatusUpdate(BaseModel):
    status: FollowUpStatus
    notes: str | None = Field(default=None, max_length=500)


class FollowUpRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    visit_id: UUID
    scheduled_date: date
    status: FollowUpStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime
