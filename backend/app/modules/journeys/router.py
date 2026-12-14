from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.journeys.schemas import (
    JourneyCompleteRequest,
    JourneyEventRead,
    JourneyHistoryEntry,
    JourneyInterruptRequest,
    JourneyOverrideRequest,
    JourneyResumeRequest,
    PatientJourneyCreate,
    PatientJourneyRead,
)
from app.modules.journeys.service import JourneyService

router = APIRouter(prefix="/journeys", tags=["Patient Journeys"])


@router.post(
    "",
    response_model=PatientJourneyRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new patient journey",
)
def create_journey(
    payload: PatientJourneyCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientJourneyRead:
    journey = JourneyService.create_journey(db, actor=current_user, payload=payload)
    return PatientJourneyRead.model_validate(journey)


@router.get(
    "/current",
    response_model=PatientJourneyRead,
    summary="Retrieve current active or resumable journey",
)
def get_current_journey(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> PatientJourneyRead:
    journey = JourneyService.get_current_journey(
        db, actor=current_user, patient_id=patient_id
    )
    return PatientJourneyRead.model_validate(journey)


@router.get(
    "/history",
    response_model=list[JourneyHistoryEntry],
    summary="Retrieve journey history and persistent audit events for patient",
)
def get_journey_history(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> list[JourneyHistoryEntry]:
    return JourneyService.get_journey_history(
        db, actor=current_user, patient_id=patient_id
    )


@router.get("/{journey_id}", response_model=PatientJourneyRead, summary="Get journey by ID")
def get_journey(
    journey_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientJourneyRead:
    journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=current_user)
    return PatientJourneyRead.model_validate(journey)


@router.get(
    "/{journey_id}/events",
    response_model=list[JourneyEventRead],
    summary="Retrieve immutable audit trail for a journey",
)
def get_journey_events(
    journey_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[JourneyEventRead]:
    events = JourneyService.list_events_for_actor(
        db, journey_id=journey_id, actor=current_user
    )
    return [JourneyEventRead.model_validate(e) for e in events]


@router.post(
    "/{journey_id}/interrupt",
    response_model=PatientJourneyRead,
    summary="Interrupt an active patient journey",
)
def interrupt_journey(
    journey_id: UUID,
    payload: JourneyInterruptRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientJourneyRead:
    journey = JourneyService.interrupt_journey(
        db, journey_id=journey_id, actor=current_user, reason=payload.reason
    )
    return PatientJourneyRead.model_validate(journey)


@router.post(
    "/{journey_id}/resume",
    response_model=PatientJourneyRead,
    summary="Resume an interrupted or on-hold patient journey",
)
def resume_journey(
    journey_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    payload: JourneyResumeRequest | None = None,
) -> PatientJourneyRead:
    journey = JourneyService.resume_journey(
        db,
        journey_id=journey_id,
        actor=current_user,
        notes=payload.notes if payload else None,
    )
    return PatientJourneyRead.model_validate(journey)


@router.post(
    "/{journey_id}/complete",
    response_model=PatientJourneyRead,
    summary="Mark a patient journey COMPLETED when all required tasks are finished",
)
def complete_journey(
    journey_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    payload: JourneyCompleteRequest | None = None,
) -> PatientJourneyRead:
    journey = JourneyService.complete_journey(
        db,
        journey_id=journey_id,
        actor=current_user,
        notes=payload.notes if payload else None,
    )
    return PatientJourneyRead.model_validate(journey)


@router.post(
    "/{journey_id}/override",
    response_model=PatientJourneyRead,
    summary="Authorised staff override of journey stage/status with audit reason",
)
def override_journey(
    journey_id: UUID,
    payload: JourneyOverrideRequest,
    staff_user: Annotated[
        User,
        Depends(require_roles(UserRole.ADMIN, UserRole.DOCTOR, UserRole.RECEPTIONIST)),
    ],
    db: Annotated[Session, Depends(get_db)],
) -> PatientJourneyRead:
    journey = JourneyService.staff_override(
        db, journey_id=journey_id, staff_user=staff_user, payload=payload
    )
    return PatientJourneyRead.model_validate(journey)
