from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DepartmentCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    floor_location: str | None = Field(default=None, max_length=100)
    is_active: bool = True
    symptom_keywords: list[str] = Field(default_factory=list)
    is_opd: bool = True


class DepartmentRead(DepartmentCreate):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime
    updated_at: datetime
