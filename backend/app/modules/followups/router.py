from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES, get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.followups.schemas import (
    FollowUpCreate,
    FollowUpRead,
    FollowUpStatusUpdate,
)
from app.modules.followups.service import FollowUpService

router = APIRouter(prefix="/follow-ups", tags=["Follow-Ups"])


@router.post(
    "",
    response_model=FollowUpRead,
    status_code=status.HTTP_201_CREATED,
    summary="Schedule a post-visit follow-up (staff only)",
)
def schedule_follow_up(
    payload: FollowUpCreate,
    staff_user: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> FollowUpRead:
    follow_up = FollowUpService.schedule_follow_up(db, payload=payload, actor=staff_user)
    return FollowUpRead.model_validate(follow_up)


@router.get("", response_model=list[FollowUpRead], summary="List follow-up records")
def list_follow_ups(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> list[FollowUpRead]:
    items = FollowUpService.list_for_actor(db, actor=current_user, patient_id=patient_id)
    return [FollowUpRead.model_validate(f) for f in items]


@router.patch(
    "/{followup_id}/status",
    response_model=FollowUpRead,
    summary="Update follow-up status",
)
def update_follow_up_status(
    followup_id: UUID,
    payload: FollowUpStatusUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FollowUpRead:
    follow_up = FollowUpService.update_status(
        db, followup_id=followup_id, actor=current_user, payload=payload
    )
    return FollowUpRead.model_validate(follow_up)
