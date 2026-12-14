from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.notifications.models import DeliveryStatus, NotificationType


class NotificationCreate(BaseModel):
    patient_id: UUID
    follow_up_id: UUID | None = None
    notification_type: NotificationType
    message: str = Field(min_length=2, max_length=2000)
    scheduled_at: datetime


class NotificationStatusUpdate(BaseModel):
    delivery_status: DeliveryStatus


class NotificationDispatchResponse(BaseModel):
    dispatched_count: int
    notification_ids: list[UUID]


class NotificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    follow_up_id: UUID | None
    notification_type: NotificationType
    message: str
    scheduled_at: datetime
    delivery_status: DeliveryStatus
    is_read: bool
    delivered_at: datetime | None
    created_at: datetime
    updated_at: datetime
