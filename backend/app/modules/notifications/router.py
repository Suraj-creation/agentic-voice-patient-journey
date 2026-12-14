from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES, get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.notifications.schemas import (
    NotificationCreate,
    NotificationDispatchResponse,
    NotificationRead,
    NotificationStatusUpdate,
)
from app.modules.notifications.service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.post(
    "",
    response_model=NotificationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Schedule a patient notification (staff only)",
)
def create_notification(
    payload: NotificationCreate,
    _staff: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationRead:
    notification = NotificationService.create_notification(db, payload=payload)
    return NotificationRead.model_validate(notification)


@router.get("", response_model=list[NotificationRead], summary="List notifications")
def list_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> list[NotificationRead]:
    items = NotificationService.list_for_actor(
        db, actor=current_user, patient_id=patient_id
    )
    return [NotificationRead.model_validate(n) for n in items]


@router.patch(
    "/{notification_id}/status",
    response_model=NotificationRead,
    summary="Update notification delivery status (staff only)",
)
def update_notification_status(
    notification_id: UUID,
    payload: NotificationStatusUpdate,
    _staff: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationRead:
    notification = NotificationService.update_delivery_status(
        db, notification_id=notification_id, payload=payload
    )
    return NotificationRead.model_validate(notification)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationRead,
    summary="Mark an in-app notification as read",
)
def mark_notification_read(
    notification_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationRead:
    notification = NotificationService.mark_as_read(
        db, notification_id=notification_id, actor=current_user
    )
    return NotificationRead.model_validate(notification)


@router.post(
    "/dispatch-due",
    response_model=NotificationDispatchResponse,
    summary="Dispatch scheduled due notifications immediately (simulated delivery, staff only)",
)
def dispatch_due_notifications(
    _staff: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    include_future_for_demo: Annotated[bool, Query()] = False,
) -> NotificationDispatchResponse:
    dispatched = NotificationService.dispatch_due_notifications(
        db, include_future_for_demo=include_future_for_demo
    )
    return NotificationDispatchResponse(
        dispatched_count=len(dispatched),
        notification_ids=[n.id for n in dispatched],
    )
