import secrets
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, inspect, or_, select, table, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationDomainError
from app.core.hospital_time import hospital_day_bounds_utc, hospital_tz, to_hospital
from app.core.security import hash_password
from app.modules.admin.audit import record_audit
from app.modules.admin.models import AuditEvent
from app.modules.admin.schemas import (
    AdminUserRead,
    AppointmentAdminRead,
    AuditRead,
    AvailabilityWindow,
    DayCount,
    DepartmentUpdate,
    DoctorAdminRead,
    DoctorUpdate,
    NamedCount,
    OverviewCounts,
    OverviewRead,
    StaffUserCreate,
    StaffUserCreated,
    SystemInfo,
    UserUpdate,
)
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.auth.models import User, UserRole
from app.modules.departments.models import Department
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import DepartmentService
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.doctors.schemas import DoctorCreate
from app.modules.doctors.service import DoctorService
from app.modules.patients.models import Patient
from app.modules.queue.models import QueueEntry
from app.modules.rag.models import KnowledgeDocument
from app.modules.registrations.models import Registration, VerificationStatus

STAFF_ROLES = tuple(r for r in UserRole if r != UserRole.PATIENT)


def _clean_list(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values if v and v.strip()))


def _clean_terms(values: list[str]) -> list[str]:
    """Search terms are stored lower-case and de-duplicated."""
    return _clean_list([v.lower() for v in values])


# ---- overview -------------------------------------------------------------------


def _safe_query(db: Session, sql: str, default: Any, required: dict[str, set[str]]) -> Any:
    """Run a raw read against a table another workstream owns; default if it is absent."""
    insp = inspect(db.get_bind())
    for tbl, cols in required.items():
        if not insp.has_table(tbl) or not cols <= {c["name"] for c in insp.get_columns(tbl)}:
            return default
    try:
        return db.execute(text(sql)).all()
    except SQLAlchemyError:
        db.rollback()
        return default


def overview(db: Session) -> OverviewRead:
    today = datetime.now(hospital_tz()).date()
    start = hospital_day_bounds_utc(today - timedelta(days=13))[0]
    end = hospital_day_bounds_utc(today)[1]
    active = Appointment.status != AppointmentStatus.CANCELLED

    when = db.scalars(
        select(Appointment.scheduled_at).where(
            Appointment.scheduled_at >= start, Appointment.scheduled_at < end, active
        )
    ).all()
    per_day = Counter(to_hospital(w).date() for w in when)
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]

    by_dept = db.execute(
        select(Department.name, func.count(Appointment.id))
        .join(Doctor, Doctor.department_id == Department.id)
        .join(Appointment, Appointment.doctor_id == Doctor.id)
        .where(active)
        .group_by(Department.name)
        .order_by(func.count(Appointment.id).desc(), Department.name)
    ).all()

    reg = dict.fromkeys((s.value for s in VerificationStatus), 0)
    for status, n in db.execute(
        select(Registration.verification_status, func.count(Registration.id)).group_by(
            Registration.verification_status
        )
    ):
        reg[status.value] = n

    def count(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    open_states = "'open','in_progress','waiting_patient','scheduled','escalated'"
    queues = _safe_query(
        db,
        f"SELECT queue, COUNT(*) FROM care_tasks WHERE status IN ({open_states}) GROUP BY queue",
        [],
        {"care_tasks": {"queue", "status"}},
    )
    escalated = _safe_query(
        db,
        "SELECT COUNT(*) FROM care_tasks WHERE status = 'escalated'",
        [(0,)],
        {"care_tasks": {"status"}},
    )
    unpaid = _safe_query(
        db,
        "SELECT COALESCE(SUM(patient_due), 0) FROM invoices "
        "WHERE status IN ('unpaid','partially_paid')",
        [(0,)],
        {"invoices": {"patient_due", "status"}},
    )
    awaiting = _safe_query(
        db,
        "SELECT COUNT(*) FROM lab_orders WHERE status = 'resulted'",
        [(0,)],
        {"lab_orders": {"status"}},
    )

    return OverviewRead(
        counts=OverviewCounts(
            patients=count(Patient),
            doctors=count(Doctor),
            active_doctors=count(Doctor, Doctor.is_active.is_(True)),
            departments=count(Department),
            staff_users=count(User, User.role != UserRole.PATIENT),
            appointments_total=count(Appointment),
        ),
        appointments_today=per_day[today],
        appointments_per_day=[DayCount(date=d, count=per_day[d]) for d in days],
        appointments_by_department=[NamedCount(name=n, count=c) for n, c in by_dept],
        registrations_by_status=reg,
        open_care_tasks_by_queue={str(q): int(c) for q, c in queues},
        escalated_tasks=int(escalated[0][0] or 0),
        unpaid_invoice_total=float(unpaid[0][0] or 0),
        lab_results_awaiting_release=int(awaiting[0][0] or 0),
    )


# ---- departments ----------------------------------------------------------------


def _get_dept(db: Session, department_id: UUID) -> Department:
    dept = db.get(Department, department_id)
    if dept is None:
        raise NotFoundError("Department not found.")
    return dept


def create_department(db: Session, actor: User, payload: DepartmentCreate) -> Department:
    dept = DepartmentService.create_department(db, payload=payload, commit=False)
    dept.symptom_keywords = _clean_terms(dept.symptom_keywords)
    record_audit(db, actor, "create", "department", dept.id, f"Created department {dept.name}")
    db.commit()
    return dept


def update_department(
    db: Session, actor: User, department_id: UUID, payload: DepartmentUpdate
) -> Department:
    dept = _get_dept(db, department_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") is not None:
        name = data["name"].strip()
        clash = db.scalar(
            select(Department.id).where(Department.name == name, Department.id != dept.id)
        )
        if clash is not None:
            raise ConflictError("Department name already exists.")
        data["name"] = name
    for key in ("name", "is_active", "symptom_keywords", "is_opd"):
        if key in data and data[key] is None:
            raise ValidationDomainError(f"{key} cannot be null.")
    if "symptom_keywords" in data:
        data["symptom_keywords"] = _clean_terms(data["symptom_keywords"])
    for key, value in data.items():
        setattr(dept, key, value)
    record_audit(
        db, actor, "update", "department", dept.id,
        f"Updated department {dept.name}: {', '.join(sorted(data)) or 'no changes'}",
    )  # fmt: skip
    db.commit()
    return dept


def delete_department(db: Session, actor: User, department_id: UUID) -> None:
    dept = _get_dept(db, department_id)
    in_use = db.scalar(
        select(func.count()).select_from(Doctor).where(Doctor.department_id == dept.id)
    ) + db.scalar(
        select(func.count()).select_from(QueueEntry).where(QueueEntry.department_id == dept.id)
    )
    if in_use:
        raise ConflictError("Department has doctors or queue history; deactivate it instead.")
    record_audit(db, actor, "delete", "department", dept.id, f"Deleted department {dept.name}")
    db.delete(dept)
    db.commit()


# ---- doctors --------------------------------------------------------------------

_DOCTOR_NOT_NULL = (
    "department_id",
    "full_name",
    "specialisation",
    "is_active",
    "languages",
    "conditions_treated",
    "consultation_modes",
)


def doctor_read(doctor: Doctor) -> DoctorAdminRead:
    out = DoctorAdminRead.model_validate(doctor)
    out.department_name = doctor.department.name if doctor.department else None
    return out


def list_doctors(
    db: Session,
    *,
    q: str | None,
    department_id: UUID | None,
    is_active: bool | None,
) -> list[Doctor]:
    stmt = select(Doctor)
    if department_id is not None:
        stmt = stmt.where(Doctor.department_id == department_id)
    if is_active is not None:
        stmt = stmt.where(Doctor.is_active.is_(is_active))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Doctor.full_name.ilike(like),
                Doctor.doctor_code.ilike(like),
                Doctor.specialisation.ilike(like),
            )
        )
    return list(db.scalars(stmt.order_by(Doctor.full_name)).all())


def create_doctor(db: Session, actor: User, payload: DoctorCreate) -> Doctor:
    if payload.user_id is not None:
        _check_user_free_for_doctor(db, payload.user_id, None)
    doctor = DoctorService.create_doctor(db, payload=payload, commit=False)
    doctor.languages = _clean_list(doctor.languages)
    summary = f"Created doctor {doctor.full_name} ({doctor.doctor_code})"
    record_audit(db, actor, "create", "doctor", doctor.id, summary)
    db.commit()
    return doctor


def _check_user_free_for_doctor(db: Session, user_id: UUID, doctor_id: UUID | None) -> None:
    if db.get(User, user_id) is None:
        raise NotFoundError("User not found.")
    taken = db.scalar(select(Doctor.id).where(Doctor.user_id == user_id))
    if taken is not None and taken != doctor_id:
        raise ConflictError("That user account is already linked to another doctor.")


def update_doctor(db: Session, actor: User, doctor_id: UUID, payload: DoctorUpdate) -> Doctor:
    doctor = DoctorService.get_doctor(db, doctor_id=doctor_id)
    data = payload.model_dump(exclude_unset=True)
    for key in _DOCTOR_NOT_NULL:
        if key in data and data[key] is None:
            raise ValidationDomainError(f"{key} cannot be null.")
    if data.get("department_id") is not None and db.get(Department, data["department_id"]) is None:
        raise NotFoundError("Department not found.")
    if data.get("user_id") is not None:
        _check_user_free_for_doctor(db, data["user_id"], doctor.id)
    for key in ("languages", "consultation_modes"):
        if key in data:
            data[key] = _clean_list(data[key])
    if "conditions_treated" in data:
        data["conditions_treated"] = _clean_terms(data["conditions_treated"])
    for key, value in data.items():
        setattr(doctor, key, value.strip() if isinstance(value, str) else value)
    record_audit(
        db, actor, "update", "doctor", doctor.id,
        f"Updated doctor {doctor.full_name}: {', '.join(sorted(data)) or 'no changes'}",
    )  # fmt: skip
    db.commit()
    return doctor


def list_availability(db: Session, doctor_id: UUID) -> list[DoctorAvailability]:
    DoctorService.get_doctor(db, doctor_id=doctor_id)
    return list(
        db.scalars(
            select(DoctorAvailability)
            .where(DoctorAvailability.doctor_id == doctor_id)
            .order_by(DoctorAvailability.day_of_week, DoctorAvailability.start_time)
        ).all()
    )


def replace_availability(
    db: Session, actor: User, doctor_id: UUID, windows: list[AvailabilityWindow]
) -> list[DoctorAvailability]:
    doctor = DoctorService.get_doctor(db, doctor_id=doctor_id)
    ordered = sorted(windows, key=lambda w: (w.day_of_week, w.start_time))
    for prev, cur in zip(ordered, ordered[1:], strict=False):
        if prev.day_of_week == cur.day_of_week and cur.start_time < prev.end_time:
            raise ValidationDomainError(
                f"Overlapping windows on day {cur.day_of_week}: "
                f"{prev.start_time:%H:%M}-{prev.end_time:%H:%M} and "
                f"{cur.start_time:%H:%M}-{cur.end_time:%H:%M}."
            )
    for old in list_availability(db, doctor_id):
        db.delete(old)
    db.flush()
    rows = [DoctorAvailability(doctor_id=doctor_id, **w.model_dump()) for w in ordered]
    db.add_all(rows)
    record_audit(
        db, actor, "replace_availability", "doctor", doctor.id,
        f"Replaced availability for {doctor.full_name}: {len(rows)} windows",
    )  # fmt: skip
    db.commit()
    return rows


# ---- patients / appointments ----------------------------------------------------


def search_patients(db: Session, q: str | None, limit: int) -> list[Patient]:
    stmt = select(Patient)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
                Patient.patient_code.ilike(like),
                Patient.email.ilike(like),
                Patient.phone.ilike(like),
                (Patient.first_name + " " + Patient.last_name).ilike(like),
            )
        )
    return list(db.scalars(stmt.order_by(Patient.created_at.desc()).limit(limit)).all())


def list_appointments(
    db: Session,
    *,
    on_date: date | None,
    status: AppointmentStatus | None,
    doctor_id: UUID | None,
    limit: int,
) -> list[AppointmentAdminRead]:
    stmt = (
        select(Appointment, Patient, Doctor, Department)
        .join(Patient, Patient.id == Appointment.patient_id)
        .join(Doctor, Doctor.id == Appointment.doctor_id)
        .join(Department, Department.id == Doctor.department_id)
    )
    if on_date is not None:
        start, end = hospital_day_bounds_utc(on_date)
        stmt = stmt.where(Appointment.scheduled_at >= start, Appointment.scheduled_at < end)
    if status is not None:
        stmt = stmt.where(Appointment.status == status)
    if doctor_id is not None:
        stmt = stmt.where(Appointment.doctor_id == doctor_id)
    rows = db.execute(stmt.order_by(Appointment.scheduled_at).limit(limit)).all()
    return [
        AppointmentAdminRead(
            id=a.id,
            scheduled_at=a.scheduled_at,
            duration_minutes=a.duration_minutes,
            status=a.status.value,
            reason_for_visit=a.reason_for_visit,
            patient_id=p.id,
            patient_name=f"{p.first_name} {p.last_name}".strip(),
            patient_code=p.patient_code,
            doctor_id=d.id,
            doctor_name=d.full_name,
            department_name=dept.name,
        )
        for a, p, d, dept in rows
    ]


# ---- users ----------------------------------------------------------------------


def list_users(
    db: Session, *, q: str | None, role: UserRole | None, include_patients: bool
) -> list[User]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    elif not include_patients:
        stmt = stmt.where(User.role != UserRole.PATIENT)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(like), User.full_name.ilike(like)))
    return list(db.scalars(stmt.order_by(User.full_name)).all())


def create_staff_user(db: Session, actor: User, payload: StaffUserCreate) -> StaffUserCreated:
    if payload.role not in STAFF_ROLES:
        raise ValidationDomainError("Role must be a staff role.")
    email = payload.email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise ConflictError("An account with this email already exists.")
    doctor = None
    if payload.doctor_id is not None:
        if payload.role != UserRole.DOCTOR:
            raise ValidationDomainError("doctor_id is only valid for role doctor.")
        doctor = DoctorService.get_doctor(db, doctor_id=payload.doctor_id)
        if doctor.user_id is not None:
            raise ConflictError("That doctor already has a login.")
    password = secrets.token_urlsafe(12)
    user = User(
        email=email,
        password_hash=hash_password(password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    if doctor is not None:
        doctor.user_id = user.id
    record_audit(
        db, actor, "create", "user", user.id, f"Created {user.role.value} account {user.email}"
    )
    db.commit()
    db.refresh(user)
    return StaffUserCreated(user=AdminUserRead.model_validate(user), temporary_password=password)


def update_user(db: Session, actor: User, user_id: UUID, payload: UserUpdate) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    changes: list[str] = []
    if payload.role is not None and payload.role != user.role:
        if user.role == UserRole.PATIENT or payload.role not in STAFF_ROLES:
            raise ValidationDomainError("Only staff accounts can change between staff roles.")
        if user.id == actor.id:
            raise ConflictError("You cannot change your own role.")
        changes.append(f"role {user.role.value} -> {payload.role.value}")
        user.role = payload.role
    if payload.is_active is not None and payload.is_active != user.is_active:
        if user.id == actor.id and not payload.is_active:
            raise ConflictError("You cannot deactivate your own account.")
        changes.append(f"is_active -> {payload.is_active}")
        user.is_active = payload.is_active
    if changes:
        record_audit(
            db, actor, "update", "user", user.id, f"Updated {user.email}: {'; '.join(changes)}"
        )
        db.commit()
    return user


# ---- audit / system -------------------------------------------------------------


def list_audit(
    db: Session, *, limit: int, entity: str | None, action: str | None
) -> list[AuditRead]:
    stmt = select(AuditEvent, User.email).outerjoin(User, User.id == AuditEvent.actor_user_id)
    if entity:
        stmt = stmt.where(AuditEvent.entity == entity)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    rows = db.execute(stmt.order_by(AuditEvent.created_at.desc()).limit(limit)).all()
    return [
        AuditRead(
            id=e.id,
            actor_user_id=e.actor_user_id,
            actor_email=email,
            action=e.action,
            entity=e.entity,
            entity_id=e.entity_id,
            summary=e.summary,
            created_at=e.created_at,
        )
        for e, email in rows
    ]


def system_info(db: Session) -> SystemInfo:
    bind = db.get_bind()
    insp = inspect(bind)
    names = sorted(n for n in insp.get_table_names() if not n.startswith("sqlite_"))
    counts = {n: db.scalar(select(func.count()).select_from(table(n))) or 0 for n in names}
    version = None
    if "alembic_version" in names:
        version = db.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
    return SystemInfo(
        database_dialect=bind.dialect.name,
        schema_version=version,
        table_row_counts=counts,
        knowledge_document_count=db.scalar(select(func.count()).select_from(KnowledgeDocument))
        or 0,
    )
