from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.db.session import get_db
from app.modules.admin import service
from app.modules.admin.schemas import (
    AdminUserRead,
    AppointmentAdminRead,
    AuditRead,
    AvailabilityRead,
    AvailabilityWindow,
    DepartmentUpdate,
    DoctorAdminRead,
    DoctorUpdate,
    OverviewRead,
    PatientAdminRead,
    StaffUserCreate,
    StaffUserCreated,
    SystemInfo,
    UserUpdate,
)
from app.modules.appointments.models import AppointmentStatus
from app.modules.auth.models import User, UserRole
from app.modules.departments.schemas import DepartmentCreate, DepartmentRead
from app.modules.departments.service import DepartmentService
from app.modules.doctors.schemas import DoctorCreate

router = APIRouter(prefix="/admin", tags=["Admin"])

Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
Db = Annotated[Session, Depends(get_db)]


@router.get("/overview", response_model=OverviewRead, summary="Admin dashboard KPIs")
def overview(_admin: Admin, db: Db) -> OverviewRead:
    return service.overview(db)


# ---- departments ----------------------------------------------------------------


@router.get("/departments", response_model=list[DepartmentRead])
def list_departments(_admin: Admin, db: Db) -> list[DepartmentRead]:
    items = DepartmentService.list_departments(db, active_only=False)
    return [DepartmentRead.model_validate(d) for d in items]


@router.post("/departments", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
def create_department(payload: DepartmentCreate, admin: Admin, db: Db) -> DepartmentRead:
    return DepartmentRead.model_validate(service.create_department(db, admin, payload))


@router.patch("/departments/{department_id}", response_model=DepartmentRead)
def update_department(
    department_id: UUID, payload: DepartmentUpdate, admin: Admin, db: Db
) -> DepartmentRead:
    return DepartmentRead.model_validate(
        service.update_department(db, admin, department_id, payload)
    )


@router.delete("/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: UUID, admin: Admin, db: Db) -> Response:
    service.delete_department(db, admin, department_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- doctors --------------------------------------------------------------------


@router.get("/doctors", response_model=list[DoctorAdminRead])
def list_doctors(
    _admin: Admin,
    db: Db,
    q: Annotated[str | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> list[DoctorAdminRead]:
    items = service.list_doctors(db, q=q, department_id=department_id, is_active=is_active)
    return [service.doctor_read(d) for d in items]


@router.post("/doctors", response_model=DoctorAdminRead, status_code=status.HTTP_201_CREATED)
def create_doctor(payload: DoctorCreate, admin: Admin, db: Db) -> DoctorAdminRead:
    return service.doctor_read(service.create_doctor(db, admin, payload))


@router.patch("/doctors/{doctor_id}", response_model=DoctorAdminRead)
def update_doctor(doctor_id: UUID, payload: DoctorUpdate, admin: Admin, db: Db) -> DoctorAdminRead:
    return service.doctor_read(service.update_doctor(db, admin, doctor_id, payload))


@router.get("/doctors/{doctor_id}/availability", response_model=list[AvailabilityRead])
def get_availability(doctor_id: UUID, _admin: Admin, db: Db) -> list[AvailabilityRead]:
    rows = service.list_availability(db, doctor_id)
    return [AvailabilityRead.model_validate(r) for r in rows]


@router.put(
    "/doctors/{doctor_id}/availability",
    response_model=list[AvailabilityRead],
    summary="Replace the whole weekly availability list",
)
def replace_availability(
    doctor_id: UUID, windows: list[AvailabilityWindow], admin: Admin, db: Db
) -> list[AvailabilityRead]:
    rows = service.replace_availability(db, admin, doctor_id, windows)
    return [AvailabilityRead.model_validate(r) for r in rows]


# ---- patients / appointments ----------------------------------------------------


@router.get("/patients", response_model=list[PatientAdminRead])
def search_patients(
    _admin: Admin,
    db: Db,
    q: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[PatientAdminRead]:
    return [PatientAdminRead.model_validate(p) for p in service.search_patients(db, q, limit)]


@router.get("/appointments", response_model=list[AppointmentAdminRead])
def list_appointments(
    _admin: Admin,
    db: Db,
    on_date: Annotated[date | None, Query(alias="date", description="Hospital-local date")] = None,
    status_filter: Annotated[AppointmentStatus | None, Query(alias="status")] = None,
    doctor_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[AppointmentAdminRead]:
    return service.list_appointments(
        db, on_date=on_date, status=status_filter, doctor_id=doctor_id, limit=limit
    )


# ---- users ----------------------------------------------------------------------


@router.get("/users", response_model=list[AdminUserRead])
def list_users(
    _admin: Admin,
    db: Db,
    q: Annotated[str | None, Query()] = None,
    role: Annotated[UserRole | None, Query()] = None,
    include_patients: Annotated[bool, Query()] = False,
) -> list[AdminUserRead]:
    users = service.list_users(db, q=q, role=role, include_patients=include_patients)
    return [AdminUserRead.model_validate(u) for u in users]


@router.post("/users", response_model=StaffUserCreated, status_code=status.HTTP_201_CREATED)
def create_user(payload: StaffUserCreate, admin: Admin, db: Db) -> StaffUserCreated:
    return service.create_staff_user(db, admin, payload)


@router.patch("/users/{user_id}", response_model=AdminUserRead)
def update_user(user_id: UUID, payload: UserUpdate, admin: Admin, db: Db) -> AdminUserRead:
    return AdminUserRead.model_validate(service.update_user(db, admin, user_id, payload))


# ---- audit / system -------------------------------------------------------------


@router.get("/audit", response_model=list[AuditRead])
def list_audit(
    _admin: Admin,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    entity: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
) -> list[AuditRead]:
    return service.list_audit(db, limit=limit, entity=entity, action=action)


@router.get("/system", response_model=SystemInfo)
def system_info(_admin: Admin, db: Db) -> SystemInfo:
    return service.system_info(db)
