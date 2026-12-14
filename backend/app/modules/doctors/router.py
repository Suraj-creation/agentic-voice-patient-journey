from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.doctors.schemas import (
    DoctorAvailabilityCreate,
    DoctorAvailabilityRead,
    DoctorCreate,
    DoctorRead,
)
from app.modules.doctors.service import DoctorService

router = APIRouter(prefix="/doctors", tags=["Doctors"])


@router.post(
    "",
    response_model=DoctorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create doctor record (admin only)",
)
def create_doctor(
    payload: DoctorCreate,
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> DoctorRead:
    doctor = DoctorService.create_doctor(db, payload=payload)
    return DoctorRead.model_validate(doctor)


@router.get("", response_model=list[DoctorRead], summary="List doctors (filterable by department)")
def list_doctors(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    department_id: Annotated[UUID | None, Query()] = None,
    specialisation: Annotated[str | None, Query()] = None,
) -> list[DoctorRead]:
    items = DoctorService.list_doctors(
        db, department_id=department_id, specialisation=specialisation
    )
    return [DoctorRead.model_validate(d) for d in items]


@router.get("/{doctor_id}", response_model=DoctorRead, summary="Get doctor by ID")
def get_doctor(
    doctor_id: UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DoctorRead:
    doctor = DoctorService.get_doctor(db, doctor_id=doctor_id)
    return DoctorRead.model_validate(doctor)


@router.get(
    "/{doctor_id}/availability",
    response_model=list[DoctorAvailabilityRead],
    summary="View doctor availability windows",
)
def get_doctor_availability(
    doctor_id: UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    day_of_week: Annotated[int | None, Query(ge=0, le=6)] = None,
) -> list[DoctorAvailabilityRead]:
    windows = DoctorService.list_availability(
        db, doctor_id=doctor_id, day_of_week=day_of_week
    )
    return [DoctorAvailabilityRead.model_validate(w) for w in windows]


@router.post(
    "/{doctor_id}/availability",
    response_model=DoctorAvailabilityRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add doctor availability window (admin/receptionist/doctor)",
)
def add_doctor_availability(
    doctor_id: UUID,
    payload: DoctorAvailabilityCreate,
    _staff: Annotated[
        User, Depends(require_roles(UserRole.ADMIN, UserRole.RECEPTIONIST, UserRole.DOCTOR))
    ],
    db: Annotated[Session, Depends(get_db)],
) -> DoctorAvailabilityRead:
    window = DoctorService.add_availability(db, doctor_id=doctor_id, payload=payload)
    return DoctorAvailabilityRead.model_validate(window)
