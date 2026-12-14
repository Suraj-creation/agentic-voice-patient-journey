from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.visits.schemas import VisitCreate, VisitRead
from app.modules.visits.service import VisitService

router = APIRouter(prefix="/visits", tags=["Visits"])


@router.post(
    "/check-in",
    response_model=VisitRead,
    status_code=status.HTTP_201_CREATED,
    summary="Check in a patient and create a hospital visit",
)
def check_in_visit(
    payload: VisitCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VisitRead:
    visit = VisitService.check_in(db, actor=current_user, payload=payload)
    return VisitRead.model_validate(visit)


@router.get("", response_model=list[VisitRead], summary="List hospital visits")
def list_visits(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> list[VisitRead]:
    items = VisitService.list_for_actor(db, actor=current_user, patient_id=patient_id)
    return [VisitRead.model_validate(v) for v in items]


@router.get("/{visit_id}", response_model=VisitRead, summary="Get visit details by ID")
def get_visit(
    visit_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VisitRead:
    visit = VisitService.get_for_actor(db, visit_id=visit_id, actor=current_user)
    return VisitRead.model_validate(visit)
