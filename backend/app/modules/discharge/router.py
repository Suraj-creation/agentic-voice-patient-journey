from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import (
    CLINICAL_ROLES,
    DISCHARGE_APPROVAL_ROLES,
    STAFF_ROLES,
    get_current_user,
    require_roles,
)
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.discharge.schemas import (
    DischargeApprovalRequest,
    DischargeCreate,
    DischargeRead,
    LocalizedDischargeRead,
)
from app.modules.discharge.service import DischargeService

router = APIRouter(prefix="/discharge", tags=["Discharge"])


@router.post(
    "",
    response_model=DischargeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a discharge record (clinical staff only)",
)
def create_discharge(
    payload: DischargeCreate,
    staff_user: Annotated[User, Depends(require_roles(*CLINICAL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> DischargeRead:
    discharge = DischargeService.create_discharge(db, payload=payload, actor=staff_user)
    return DischargeRead.model_validate(discharge)


@router.post(
    "/{discharge_id}/approve",
    response_model=DischargeRead,
    summary="Approve or reject discharge instructions (doctor/admin only)",
)
def approve_discharge(
    discharge_id: UUID,
    payload: DischargeApprovalRequest,
    staff_user: Annotated[User, Depends(require_roles(*DISCHARGE_APPROVAL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> DischargeRead:
    discharge = DischargeService.approve_discharge(
        db, discharge_id=discharge_id, staff_user=staff_user, payload=payload
    )
    return DischargeRead.model_validate(discharge)


@router.get(
    "",
    response_model=list[DischargeRead],
    summary="List all discharge records (staff only)",
)
def list_discharges(
    _staff: Annotated[User, Depends(require_roles(*STAFF_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> list[DischargeRead]:
    items = DischargeService.list_discharges(db)
    return [DischargeRead.model_validate(d) for d in items]


@router.get(
    "/visit/{visit_id}",
    response_model=DischargeRead,
    summary="Get discharge record for a visit",
)
def get_discharge_for_visit(
    visit_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DischargeRead:
    discharge = DischargeService.get_by_visit_for_actor(
        db, visit_id=visit_id, actor=current_user
    )
    return DischargeRead.model_validate(discharge)


@router.get(
    "/visit/{visit_id}/localized",
    response_model=LocalizedDischargeRead,
    summary="Get discharge instructions in target language if staff-approved translation exists",
)
def get_localized_discharge_for_visit(
    visit_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    language: str = "en",
) -> LocalizedDischargeRead:
    return DischargeService.get_localized_by_visit_for_actor(
        db, visit_id=visit_id, actor=current_user, requested_language=language
    )
