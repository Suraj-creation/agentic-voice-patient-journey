from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.queue.models import QueueStatus


class QueueEntryCreate(BaseModel):
    visit_id: UUID
    department_id: UUID
    queue_date: date | None = None


class QueueStatusUpdateRequest(BaseModel):
    status: QueueStatus


class QueueEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    visit_id: UUID
    department_id: UUID
    queue_date: date
    queue_number: int
    ticket_code: str
    status: QueueStatus
    called_at: datetime | None
    created_at: datetime
    updated_at: datetime


class QueuePositionRead(BaseModel):
    queue_entry: QueueEntryRead
    position_ahead: int
    estimated_wait_minutes: int
    wait_time_is_synthetic_estimate: bool = True
    wait_time_disclaimer: str = "Simulated queue wait estimate for demonstration only."


class QueueBoardItemRead(BaseModel):
    queue_id: UUID
    ticket_code: str
    queue_number: int
    department_id: UUID
    status: QueueStatus
    called_at: datetime | None
    position_ahead: int
    estimated_wait_minutes: int
    wait_time_is_synthetic_estimate: bool = True
    wait_time_disclaimer: str = "Simulated queue wait estimate for demonstration only."
    is_mine: bool
    visit_id: UUID | None = None
