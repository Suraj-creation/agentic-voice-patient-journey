from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_roles
from app.db.session import get_db
from app.modules.auth.models import User, UserRole
from app.modules.departments.schemas import DepartmentCreate, DepartmentRead
from app.modules.departments.service import DepartmentService

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.post(
    "",
    response_model=DepartmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create hospital department (admin only)",
)
def create_department(
    payload: DepartmentCreate,
    _admin: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
) -> DepartmentRead:
    dept = DepartmentService.create_department(db, payload=payload)
    return DepartmentRead.model_validate(dept)


@router.get("", response_model=list[DepartmentRead], summary="List hospital departments")
def list_departments(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    active_only: Annotated[bool, Query()] = True,
) -> list[DepartmentRead]:
    items = DepartmentService.list_departments(db, active_only=active_only)
    return [DepartmentRead.model_validate(d) for d in items]


@router.get("/{department_id}", response_model=DepartmentRead, summary="Get department by ID")
def get_department(
    department_id: UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DepartmentRead:
    dept = DepartmentService.get_department(db, department_id=department_id)
    return DepartmentRead.model_validate(dept)
