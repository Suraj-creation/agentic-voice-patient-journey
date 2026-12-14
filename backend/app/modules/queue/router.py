from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES, get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.queue.schemas import (
    QueueBoardItemRead,
    QueueEntryCreate,
    QueueEntryRead,
    QueuePositionRead,
    QueueStatusUpdateRequest,
)
from app.modules.queue.service import QueueService

router = APIRouter(prefix="/queue", tags=["Queue Management"])


@router.post(
    "/entries",
    response_model=QueueEntryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a queue entry for a checked-in visit (staff only)",
)
def create_queue_entry(
    payload: QueueEntryCreate,
    staff_user: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> QueueEntryRead:
    entry = QueueService.create_queue_entry(db, payload=payload, actor=staff_user)
    return QueueEntryRead.model_validate(entry)


@router.patch(
    "/entries/{queue_id}/status",
    response_model=QueueEntryRead,
    summary="Update queue entry status (staff only)",
)
def update_queue_status(
    queue_id: UUID,
    payload: QueueStatusUpdateRequest,
    staff_user: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> QueueEntryRead:
    entry = QueueService.update_status(
        db, queue_id=queue_id, new_status=payload.status, actor=staff_user
    )
    return QueueEntryRead.model_validate(entry)


@router.get(
    "/position/{visit_id}",
    response_model=QueuePositionRead,
    summary="Retrieve queue position for a visit",
)
def get_queue_position(
    visit_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> QueuePositionRead:
    return QueueService.get_position_for_visit(db, visit_id=visit_id, actor=current_user)


@router.post(
    "/department/{department_id}/call-next",
    response_model=QueueEntryRead,
    summary="Call the next waiting patient ticket in a department (staff only)",
)
def call_next_in_department(
    department_id: UUID,
    staff_user: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    queue_date: Annotated[date | None, Query()] = None,
) -> QueueEntryRead:
    entry = QueueService.call_next_waiting(
        db, department_id=department_id, actor=staff_user, queue_date=queue_date
    )
    return QueueEntryRead.model_validate(entry)


@router.get(
    "/department/{department_id}",
    response_model=list[QueueBoardItemRead],
    summary="View department queue board (anonymized for patients)",
)
def get_department_queue(
    department_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    queue_date: Annotated[date | None, Query()] = None,
) -> list[QueueBoardItemRead]:
    return QueueService.list_department_queue(
        db, department_id=department_id, actor=current_user, queue_date=queue_date
    )
