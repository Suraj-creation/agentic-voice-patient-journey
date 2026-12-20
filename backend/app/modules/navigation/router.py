from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.modules.appointments.schemas import AvailableSlotRead
from app.modules.appointments.service import AppointmentService
from app.modules.departments.models import Department
from app.modules.navigation.service import BLOCKS, FLOORS, directions, doctors_by_room, list_rooms

router = APIRouter(prefix="/hospital-map", tags=["Hospital Navigation"])


class MapDoctor(BaseModel):
    id: UUID
    full_name: str
    specialisation: str


class MapRoom(BaseModel):
    code: str
    block: str
    name: str
    purpose: str
    category: str
    department: str | None
    aliases: list[str]
    directions: list[str]
    doctors: list[MapDoctor]


class MapFloor(BaseModel):
    level: int
    label: str
    rooms: list[MapRoom]


class HospitalMap(BaseModel):
    timezone: str
    blocks: dict[str, str]
    floors: list[MapFloor]


@router.get("", response_model=HospitalMap)
def get_hospital_map(db: Annotated[Session, Depends(get_db)]) -> HospitalMap:
    rooms = list_rooms(db)
    doctors = doctors_by_room(db, rooms)
    departments = dict(db.execute(select(Department.id, Department.name)).all())
    floors: dict[int, list[MapRoom]] = {level: [] for level in FLOORS}
    for room in rooms:
        floors[room.floor].append(
            MapRoom(
                code=room.code,
                block=room.block,
                name=room.name,
                purpose=room.purpose,
                category=room.category,
                department=departments.get(room.department_id),
                aliases=room.aliases,
                directions=directions(room),
                doctors=[
                    MapDoctor(id=d.id, full_name=d.full_name, specialisation=d.specialisation)
                    for d in doctors.get(room.code, [])
                ],
            )
        )
    return HospitalMap(
        timezone=get_settings().AGENT_TIMEZONE,
        blocks=BLOCKS,
        floors=[
            MapFloor(level=level, label=FLOORS[level], rooms=items)
            for level, items in floors.items()
        ],
    )


@router.get("/slots", response_model=list[AvailableSlotRead])
def map_slots(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    doctor_id: Annotated[UUID, Query()],
    target_date: Annotated[date, Query()],
) -> list[AvailableSlotRead]:
    """Public bookable times for an active doctor assigned to a mapped room."""
    response.headers["Cache-Control"] = "no-store"
    mapped = doctors_by_room(db, list_rooms(db))
    if not any(doctor.id == doctor_id for doctors in mapped.values() for doctor in doctors):
        return []
    return AppointmentService.get_available_slots(db, doctor_id=doctor_id, target_date=target_date)
