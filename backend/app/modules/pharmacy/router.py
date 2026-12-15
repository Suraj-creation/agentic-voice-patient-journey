from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.care.schemas import CareTaskPatientRead
from app.modules.pharmacy.models import PrescriptionStatus
from app.modules.pharmacy.schemas import (
    PrescriptionCreate,
    PrescriptionPatientRead,
    PrescriptionStaffRead,
    PrescriptionUpdate,
    RefillRequest,
)
from app.modules.pharmacy.service import PHARMACY_ACTORS, PharmacyService

router = APIRouter(prefix="/prescriptions", tags=["Pharmacy"])

Db = Annotated[Session, Depends(get_db)]
PatientUser = Annotated[User, Depends(require_roles(UserRole.PATIENT))]
DoctorUser = Annotated[User, Depends(require_roles(UserRole.DOCTOR))]
PharmacyUser = Annotated[User, Depends(require_roles(*PHARMACY_ACTORS))]


@router.get("/mine", response_model=list[PrescriptionPatientRead])
def my_prescriptions(actor: PatientUser, db: Db) -> list[PrescriptionPatientRead]:
    return PharmacyService.for_patient(db, actor=actor)


@router.post(
    "/{prescription_id}/refill",
    response_model=CareTaskPatientRead,
    status_code=status.HTTP_201_CREATED,
    summary="Request a refill (creates a pharmacy task)",
)
def request_refill(
    prescription_id: UUID, actor: PatientUser, db: Db, payload: RefillRequest | None = None
) -> CareTaskPatientRead:
    return PharmacyService.request_refill(
        db,
        actor=actor,
        prescription_id=prescription_id,
        message=payload.message if payload else None,
    )


@router.get("", response_model=list[PrescriptionStaffRead])
def list_prescriptions(
    actor: PharmacyUser,
    db: Db,
    patient_id: UUID | None = None,
    rx_status: Annotated[PrescriptionStatus | None, Query(alias="status")] = None,
) -> list[PrescriptionStaffRead]:
    return PharmacyService.list_prescriptions(
        db, actor=actor, patient_id=patient_id, status=rx_status
    )


@router.post("", response_model=PrescriptionStaffRead, status_code=status.HTTP_201_CREATED)
def create_prescription(
    payload: PrescriptionCreate, actor: DoctorUser, db: Db
) -> PrescriptionStaffRead:
    return PharmacyService.create(db, actor=actor, payload=payload)


@router.patch("/{prescription_id}", response_model=PrescriptionStaffRead)
def update_prescription(
    prescription_id: UUID, payload: PrescriptionUpdate, actor: PharmacyUser, db: Db
) -> PrescriptionStaffRead:
    return PharmacyService.update(db, actor=actor, prescription_id=prescription_id, payload=payload)
