from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.modules.appointments.models import AppointmentStatus
from app.modules.appointments.schemas import (
    AppointmentCreate,
    AppointmentRead,
    AppointmentRescheduleRequest,
    AvailableSlotRead,
)
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.get(
    "/slots",
    response_model=list[AvailableSlotRead],
    summary="Retrieve available appointment slots for a date",
)
def list_available_slots(
    target_date: Annotated[date, Query()],
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    doctor_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
) -> list[AvailableSlotRead]:
    return AppointmentService.get_available_slots(
        db,
        target_date=target_date,
        doctor_id=doctor_id,
        department_id=department_id,
    )


@router.post(
    "",
    response_model=AppointmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Book an appointment atomically (prevents double booking)",
)
def book_appointment(
    payload: AppointmentCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AppointmentRead:
    appt = AppointmentService.book_appointment(db, actor=current_user, payload=payload)
    return AppointmentRead.model_validate(appt)


@router.get("", response_model=list[AppointmentRead], summary="View appointments")
def list_appointments(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
    doctor_id: Annotated[UUID | None, Query()] = None,
    status_filter: Annotated[AppointmentStatus | None, Query(alias="status")] = None,
) -> list[AppointmentRead]:
    items = AppointmentService.list_for_actor(
        db,
        actor=current_user,
        patient_id=patient_id,
        doctor_id=doctor_id,
        status_filter=status_filter,
    )
    return [AppointmentRead.model_validate(a) for a in items]


@router.get("/{appointment_id}", response_model=AppointmentRead, summary="Get appointment by ID")
def get_appointment(
    appointment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AppointmentRead:
    appt = AppointmentService.get_for_actor(
        db, appointment_id=appointment_id, actor=current_user
    )
    return AppointmentRead.model_validate(appt)


@router.post(
    "/{appointment_id}/cancel",
    response_model=AppointmentRead,
    summary="Cancel an appointment",
)
def cancel_appointment(
    appointment_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AppointmentRead:
    appt = AppointmentService.cancel_appointment(
        db, appointment_id=appointment_id, actor=current_user
    )
    return AppointmentRead.model_validate(appt)


@router.post(
    "/{appointment_id}/reschedule",
    response_model=AppointmentRead,
    summary="Reschedule an appointment atomically",
)
def reschedule_appointment(
    appointment_id: UUID,
    payload: AppointmentRescheduleRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AppointmentRead:
    appt = AppointmentService.reschedule_appointment(
        db, appointment_id=appointment_id, actor=current_user, payload=payload
    )
    return AppointmentRead.model_validate(appt)
