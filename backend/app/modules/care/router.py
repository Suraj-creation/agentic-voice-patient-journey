from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.care.models import CareQueue, CareTaskStatus
from app.modules.care.schemas import (
    CareMessageCreate,
    CareTaskCreate,
    CareTaskPatientRead,
    CareTaskStaffRead,
    CareTaskUpdate,
    UnreadMessage,
)
from app.modules.care.service import CareService

router = APIRouter(prefix="/care", tags=["Care coordination"])

STAFF_ROLES_CARE = tuple(r for r in UserRole if r != UserRole.PATIENT)

CurrentUser = Annotated[User, Depends(get_current_user)]
StaffUser = Annotated[User, Depends(require_roles(*STAFF_ROLES_CARE))]
PatientUser = Annotated[User, Depends(require_roles(UserRole.PATIENT))]
Db = Annotated[Session, Depends(get_db)]


@router.post(
    "/tasks",
    response_model=CareTaskPatientRead | CareTaskStaffRead,
    status_code=status.HTTP_201_CREATED,
    summary="Patient creates a care task; staff start an outbound task",
)
def create_task(payload: CareTaskCreate, actor: CurrentUser, db: Db):
    return CareService.create_task(db, actor=actor, payload=payload)


@router.get("/tasks/mine", response_model=list[CareTaskPatientRead])
def my_tasks(
    actor: PatientUser,
    db: Db,
    task_status: Annotated[CareTaskStatus | None, Query(alias="status")] = None,
) -> list[CareTaskPatientRead]:
    return CareService.list_for_patient(db, actor=actor, status=task_status)


@router.get("/unread", response_model=list[UnreadMessage], summary="Unread staff messages")
def unread(actor: PatientUser, db: Db) -> list[UnreadMessage]:
    return CareService.unread_for_patient(db, actor=actor)


@router.get("/inbox", response_model=list[CareTaskStaffRead], summary="Staff queue inbox")
def inbox(
    actor: StaffUser,
    db: Db,
    queue: CareQueue | None = None,
    task_status: Annotated[CareTaskStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[CareTaskStaffRead]:
    return CareService.list_inbox(db, actor=actor, queue=queue, status=task_status, limit=limit)


@router.get(
    "/tasks/{task_id}",
    response_model=CareTaskStaffRead | CareTaskPatientRead,
    summary="Task detail: patient-visible messages for patients, full thread for staff",
)
def get_task(task_id: UUID, actor: CurrentUser, db: Db):
    if actor.role == UserRole.PATIENT:
        return CareService.get_for_patient(db, actor=actor, task_id=task_id)
    return CareService.get_for_staff(db, actor=actor, task_id=task_id)


@router.post(
    "/tasks/{task_id}/messages",
    response_model=CareTaskStaffRead | CareTaskPatientRead,
    status_code=status.HTTP_201_CREATED,
)
def post_message(task_id: UUID, payload: CareMessageCreate, actor: CurrentUser, db: Db):
    if actor.role == UserRole.PATIENT:
        return CareService.add_patient_message(db, actor=actor, task_id=task_id, body=payload.body)
    return CareService.reply(db, actor=actor, task_id=task_id, payload=payload)


@router.post("/tasks/{task_id}/cancel", response_model=CareTaskPatientRead)
def cancel_task(task_id: UUID, actor: PatientUser, db: Db) -> CareTaskPatientRead:
    return CareService.cancel(db, actor=actor, task_id=task_id)


@router.post("/tasks/{task_id}/read", summary="Mark staff messages on a task as read")
def mark_read(task_id: UUID, actor: PatientUser, db: Db) -> dict[str, int]:
    return {"marked": CareService.mark_read(db, actor=actor, task_id=task_id)}


@router.patch("/tasks/{task_id}", response_model=CareTaskStaffRead)
def update_task(
    task_id: UUID, payload: CareTaskUpdate, actor: StaffUser, db: Db
) -> CareTaskStaffRead:
    return CareService.update(db, actor=actor, task_id=task_id, payload=payload)
