from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.modules.departments.models import Department
from app.modules.departments.schemas import DepartmentCreate


class DepartmentService:
    """Domain service for hospital departments."""

    @staticmethod
    def create_department(
        db: Session, *, payload: DepartmentCreate, commit: bool = True
    ) -> Department:
        code = payload.code.strip().upper()
        name = payload.name.strip()
        if db.scalar(select(Department).where(Department.code == code)) is not None:
            raise ConflictError("Department code already exists.")
        if db.scalar(select(Department).where(Department.name == name)) is not None:
            raise ConflictError("Department name already exists.")

        dept = Department(
            code=code,
            name=name,
            description=payload.description,
            floor_location=payload.floor_location,
            is_active=payload.is_active,
            symptom_keywords=payload.symptom_keywords,
            is_opd=payload.is_opd,
        )
        db.add(dept)
        if commit:
            db.commit()
            db.refresh(dept)
        else:
            db.flush()
        return dept

    @staticmethod
    def list_departments(db: Session, *, active_only: bool = True) -> list[Department]:
        stmt = select(Department)
        if active_only:
            stmt = stmt.where(Department.is_active.is_(True))
        return list(db.scalars(stmt.order_by(Department.name.asc())).all())

    @staticmethod
    def get_department(db: Session, *, department_id: UUID) -> Department:
        dept = db.get(Department, department_id)
        if dept is None:
            raise NotFoundError("Department not found.")
        return dept
