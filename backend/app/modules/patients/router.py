from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES, get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.patients.schemas import PatientCreate, PatientRead, PatientUpdate
from app.modules.patients.service import PatientService

router = APIRouter(prefix="/patients", tags=["Patients"])


@router.post(
    "",
    response_model=PatientRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a synthetic patient profile",
)
def create_patient_profile(
    payload: PatientCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientRead:
    patient = PatientService.create_profile(db, actor=current_user, payload=payload)
    return PatientRead.model_validate(patient)


@router.get("/me", response_model=PatientRead, summary="Get authenticated patient's own profile")
def get_my_patient_profile(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientRead:
    patient = PatientService.get_for_user(db, user_id=current_user.id)
    return PatientRead.model_validate(patient)


@router.patch(
    "/me",
    response_model=PatientRead,
    summary="Update authenticated patient's own profile",
)
def update_my_patient_profile(
    payload: PatientUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientRead:
    patient = PatientService.update_for_actor(
        db, patient_id=None, actor=current_user, payload=payload
    )
    return PatientRead.model_validate(patient)


@router.get(
    "/search",
    response_model=list[PatientRead],
    summary="Search patients (staff only)",
)
def search_patients(
    _staff_user: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[PatientRead]:
    items = PatientService.search_patients(db, query=q)
    return [PatientRead.model_validate(p) for p in items]


@router.get("/{patient_id}", response_model=PatientRead, summary="Get patient profile by ID")
def get_patient_profile(
    patient_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientRead:
    patient = PatientService.get_by_id_for_actor(db, patient_id=patient_id, actor=current_user)
    return PatientRead.model_validate(patient)


@router.patch(
    "/{patient_id}",
    response_model=PatientRead,
    summary="Update patient profile by ID",
)
def update_patient_profile(
    patient_id: UUID,
    payload: PatientUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PatientRead:
    patient = PatientService.update_for_actor(
        db, patient_id=patient_id, actor=current_user, payload=payload
    )
    return PatientRead.model_validate(patient)
