from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.discharge.schemas import DischargeCreate, DischargeRead  # noqa: F401
from app.modules.queue.schemas import QueueEntryCreate, QueueEntryRead  # noqa: F401
from app.modules.visits.models import VisitStatus


class VisitCreate(BaseModel):
    patient_id: UUID | None = None
    appointment_id: UUID | None = None
    journey_id: UUID | None = None
    doctor_id: UUID | None = None
    status: VisitStatus = VisitStatus.CHECKED_IN


class VisitRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    appointment_id: UUID | None
    journey_id: UUID | None
    doctor_id: UUID | None
    check_in_at: datetime
    status: VisitStatus
    created_at: datetime
    updated_at: datetime
