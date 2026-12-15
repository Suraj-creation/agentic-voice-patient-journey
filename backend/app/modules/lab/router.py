from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.lab.models import LabOrderStatus
from app.modules.lab.schemas import (
    LabOrderCreate,
    LabOrderPatientRead,
    LabOrderStaffRead,
    LabOrderUpdate,
    LabResultsCreate,
)
from app.modules.lab.service import LAB_ACTORS, LabService

router = APIRouter(prefix="/lab", tags=["Lab"])

Db = Annotated[Session, Depends(get_db)]
PatientUser = Annotated[User, Depends(require_roles(UserRole.PATIENT))]
LabUser = Annotated[User, Depends(require_roles(*LAB_ACTORS))]


@router.get("/orders/mine", response_model=list[LabOrderPatientRead], summary="Released results")
def my_orders(actor: PatientUser, db: Db) -> list[LabOrderPatientRead]:
    return LabService.released_for_patient(db, actor=actor)


@router.get("/orders", response_model=list[LabOrderStaffRead])
def list_orders(
    actor: LabUser,
    db: Db,
    patient_id: UUID | None = None,
    order_status: Annotated[LabOrderStatus | None, Query(alias="status")] = None,
) -> list[LabOrderStaffRead]:
    return LabService.list_orders(db, actor=actor, patient_id=patient_id, status=order_status)


@router.post("/orders", response_model=LabOrderStaffRead, status_code=status.HTTP_201_CREATED)
def create_order(payload: LabOrderCreate, actor: LabUser, db: Db) -> LabOrderStaffRead:
    return LabService.create_order(db, actor=actor, payload=payload)


@router.patch("/orders/{order_id}", response_model=LabOrderStaffRead)
def update_order(
    order_id: UUID, payload: LabOrderUpdate, actor: LabUser, db: Db
) -> LabOrderStaffRead:
    return LabService.update_order(db, actor=actor, order_id=order_id, payload=payload)


@router.post("/orders/{order_id}/results", response_model=LabOrderStaffRead)
def add_results(
    order_id: UUID, payload: LabResultsCreate, actor: LabUser, db: Db
) -> LabOrderStaffRead:
    return LabService.add_results(db, actor=actor, order_id=order_id, payload=payload)


@router.post("/orders/{order_id}/release", response_model=LabOrderStaffRead)
def release_order(order_id: UUID, actor: LabUser, db: Db) -> LabOrderStaffRead:
    return LabService.release(db, actor=actor, order_id=order_id)
