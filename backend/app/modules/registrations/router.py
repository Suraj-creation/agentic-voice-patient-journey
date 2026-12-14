from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.registrations.schemas import (
    RegistrationCreate,
    RegistrationRead,
    RegistrationVerifyRequest,
)
from app.modules.registrations.service import RegistrationService

router = APIRouter(prefix="/registrations", tags=["Registrations"])


@router.post(
    "",
    response_model=RegistrationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Submit patient registration information",
)
def submit_registration(
    payload: RegistrationCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RegistrationRead:
    reg = RegistrationService.submit_registration(db, actor=current_user, payload=payload)
    return RegistrationRead.model_validate(reg)


@router.get("", response_model=list[RegistrationRead], summary="List registrations")
def list_registrations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    patient_id: Annotated[UUID | None, Query()] = None,
) -> list[RegistrationRead]:
    items = RegistrationService.list_for_actor(
        db, actor=current_user, patient_id=patient_id
    )
    return [RegistrationRead.model_validate(r) for r in items]


@router.get(
    "/{registration_id}",
    response_model=RegistrationRead,
    summary="Retrieve registration status",
)
def get_registration(
    registration_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RegistrationRead:
    reg = RegistrationService.get_for_actor(
        db, registration_id=registration_id, actor=current_user
    )
    return RegistrationRead.model_validate(reg)


@router.post(
    "/{registration_id}/verify",
    response_model=RegistrationRead,
    summary="Approve or reject patient registration (receptionist/admin only)",
)
def verify_registration(
    registration_id: UUID,
    payload: RegistrationVerifyRequest,
    staff_user: Annotated[
        User, Depends(require_roles(UserRole.RECEPTIONIST, UserRole.ADMIN))
    ],
    db: Annotated[Session, Depends(get_db)],
) -> RegistrationRead:
    reg = RegistrationService.verify_registration(
        db, registration_id=registration_id, staff_user=staff_user, payload=payload
    )
    return RegistrationRead.model_validate(reg)
