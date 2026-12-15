from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.modules.auth.models import UserRole
from app.modules.doctors.schemas import DoctorRead, check_modes

# ---- overview -------------------------------------------------------------------


class DayCount(BaseModel):
    date: date
    count: int


class NamedCount(BaseModel):
    name: str
    count: int


class OverviewCounts(BaseModel):
    patients: int
    doctors: int
    active_doctors: int
    departments: int
    staff_users: int
    appointments_total: int


class OverviewRead(BaseModel):
    counts: OverviewCounts
    appointments_today: int
    appointments_per_day: list[DayCount]
    appointments_by_department: list[NamedCount]
    registrations_by_status: dict[str, int]
    # Care/billing/lab figures come from phase-11 tables; 0/empty until those tables exist.
    open_care_tasks_by_queue: dict[str, int]
    escalated_tasks: int
    unpaid_invoice_total: float
    lab_results_awaiting_release: int


# ---- departments ----------------------------------------------------------------


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    floor_location: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None
    symptom_keywords: list[str] | None = None
    is_opd: bool | None = None


# ---- doctors --------------------------------------------------------------------


class DoctorAdminRead(DoctorRead):
    department_name: str | None = None


class DoctorUpdate(BaseModel):
    department_id: UUID | None = None
    user_id: UUID | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    specialisation: str | None = Field(default=None, min_length=2, max_length=120)
    is_active: bool | None = None
    qualifications: str | None = Field(default=None, max_length=255)
    bio: str | None = None
    years_experience: int | None = Field(default=None, ge=0, le=70)
    languages: list[str] | None = None
    conditions_treated: list[str] | None = None
    consultation_modes: list[str] | None = None
    consultation_fee: int | None = Field(default=None, ge=0)
    room: str | None = Field(default=None, max_length=120)

    @field_validator("consultation_modes")
    @classmethod
    def _modes(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else check_modes(v)


class AvailabilityWindow(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(default=30, gt=0, le=240)
    is_available: bool = True

    @model_validator(mode="after")
    def _order(self) -> "AvailabilityWindow":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class AvailabilityRead(AvailabilityWindow):
    model_config = ConfigDict(from_attributes=True)

    id: UUID


# ---- patients / appointments ----------------------------------------------------


class PatientAdminRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_code: str
    first_name: str
    last_name: str
    email: str | None
    phone: str | None
    date_of_birth: date | None
    user_id: UUID | None
    created_at: datetime


class AppointmentAdminRead(BaseModel):
    id: UUID
    scheduled_at: datetime
    duration_minutes: int
    status: str
    reason_for_visit: str | None
    patient_id: UUID
    patient_name: str
    patient_code: str
    doctor_id: UUID
    doctor_name: str
    department_name: str


# ---- users ----------------------------------------------------------------------


class AdminUserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class StaffUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    role: UserRole
    doctor_id: UUID | None = Field(
        default=None, description="Link this login to an existing doctor profile (role doctor)."
    )


class StaffUserCreated(BaseModel):
    user: AdminUserRead
    temporary_password: str = Field(description="Shown once; hand it to the staff member.")


class UserUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None


# ---- audit / system -------------------------------------------------------------


class AuditRead(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    actor_email: str | None
    action: str
    entity: str
    entity_id: str | None
    summary: str
    created_at: datetime


class SystemInfo(BaseModel):
    database_dialect: str
    schema_version: str | None
    table_row_counts: dict[str, int]
    knowledge_document_count: int
