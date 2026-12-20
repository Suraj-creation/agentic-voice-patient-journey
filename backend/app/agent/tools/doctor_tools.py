import re
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.departments.service import DepartmentService
from app.modules.doctors.service import DoctorService
from app.modules.navigation.service import doctor_locations

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class SearchDoctorsInput(BaseModel):
    specialisation_or_department: str | None = Field(default=None, max_length=120)
    doctor_name: str | None = Field(default=None, max_length=120)


class DoctorSummaryItem(BaseModel):
    doctor_id: str
    doctor_code: str
    full_name: str
    specialisation: str
    department_id: str
    department_name: str | None = None
    location: str | None = None
    is_active: bool


class SearchDoctorsOutput(BaseModel):
    summary: str
    count: int
    doctors: list[DoctorSummaryItem]


class GetDoctorDetailsInput(BaseModel):
    doctor_id: UUID


class GetDoctorDetailsOutput(BaseModel):
    summary: str
    doctor: DoctorSummaryItem
    floor_location: str | None = None


class GetDoctorAvailabilityInput(BaseModel):
    doctor_id: UUID
    day_of_week: int | None = Field(default=None, ge=0, le=6)


class AvailabilityWindowItem(BaseModel):
    availability_id: str
    day_of_week: int
    start_time: str
    end_time: str
    slot_duration_minutes: int
    is_available: bool


class GetDoctorAvailabilityOutput(BaseModel):
    summary: str
    doctor_id: str
    doctor_name: str
    windows: list[AvailabilityWindowItem]


def _dept_name_map(ctx: ToolExecutionContext) -> dict[UUID, Any]:
    depts = DepartmentService.list_departments(ctx.db, active_only=False)
    return {d.id: d for d in depts}


def _handle_search_doctors(
    ctx: ToolExecutionContext, args: SearchDoctorsInput
) -> SearchDoctorsOutput:
    depts = DepartmentService.list_departments(ctx.db, active_only=True)
    dept_map = {d.id: d for d in depts}

    matched_dept_id: UUID | None = None
    query = (args.specialisation_or_department or "").strip().lower()
    if query:
        for dept in depts:
            if query in dept.name.lower() or query == dept.code.lower():
                matched_dept_id = dept.id
                break

    doctors = DoctorService.list_doctors(
        ctx.db,
        department_id=matched_dept_id,
        specialisation=None if matched_dept_id else args.specialisation_or_department,
        active_only=True,
    )
    if args.doctor_name:
        # "Dr. Rao" must match "Dr. Ananya Rao": every spoken name part has to appear.
        spoken = re.findall(r"[^\W\d_]+", args.doctor_name.lower())
        parts = [t for t in spoken if t not in {"dr", "doctor"}]
        if parts:
            doctors = [d for d in doctors if all(t in d.full_name.lower() for t in parts)]

    locations = doctor_locations(ctx.db, doctors)
    items = [
        DoctorSummaryItem(
            doctor_id=str(doc.id),
            doctor_code=doc.doctor_code,
            full_name=doc.full_name,
            specialisation=doc.specialisation,
            department_id=str(doc.department_id),
            department_name=dept_map[doc.department_id].name
            if doc.department_id in dept_map
            else None,
            location=locations.get(doc.id),
            is_active=doc.is_active,
        )
        for doc in doctors
    ]
    return SearchDoctorsOutput(
        summary=f"Found {len(items)} active doctor(s).",
        count=len(items),
        doctors=items,
    )


def _handle_get_doctor_details(
    ctx: ToolExecutionContext, args: GetDoctorDetailsInput
) -> GetDoctorDetailsOutput:
    doc = DoctorService.get_doctor(ctx.db, doctor_id=args.doctor_id)
    dept_map = _dept_name_map(ctx)
    dept = dept_map.get(doc.department_id)
    return GetDoctorDetailsOutput(
        summary=f"Retrieved profile for {doc.full_name} ({doc.specialisation}).",
        doctor=DoctorSummaryItem(
            doctor_id=str(doc.id),
            doctor_code=doc.doctor_code,
            full_name=doc.full_name,
            specialisation=doc.specialisation,
            department_id=str(doc.department_id),
            department_name=dept.name if dept else None,
            location=doctor_locations(ctx.db, [doc]).get(doc.id),
            is_active=doc.is_active,
        ),
        floor_location=dept.floor_location if dept else None,
    )


def _handle_get_doctor_availability(
    ctx: ToolExecutionContext, args: GetDoctorAvailabilityInput
) -> GetDoctorAvailabilityOutput:
    doc = DoctorService.get_doctor(ctx.db, doctor_id=args.doctor_id)
    windows = DoctorService.list_availability(
        ctx.db, doctor_id=doc.id, day_of_week=args.day_of_week
    )
    items = [
        AvailabilityWindowItem(
            availability_id=str(w.id),
            day_of_week=w.day_of_week,
            start_time=w.start_time.strftime("%H:%M"),
            end_time=w.end_time.strftime("%H:%M"),
            slot_duration_minutes=w.slot_duration_minutes,
            is_available=w.is_available,
        )
        for w in windows
    ]
    return GetDoctorAvailabilityOutput(
        summary=f"Found {len(items)} recurring availability window(s) for {doc.full_name}.",
        doctor_id=str(doc.id),
        doctor_name=doc.full_name,
        windows=items,
    )


def build_doctor_tools() -> list[RegisteredTool]:
    """Build all read-only doctor discovery tools."""
    return [
        RegisteredTool(
            name="search_doctors",
            category="doctor",
            description="Search active hospital doctors by name, specialisation, or department.",
            activity_label="Searching doctors...",
            input_schema=SearchDoctorsInput,
            output_schema=SearchDoctorsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_search_doctors,
        ),
        RegisteredTool(
            name="get_doctor_details",
            category="doctor",
            description="Retrieve profile details and department location for a specific doctor.",
            activity_label="Checking doctor details...",
            input_schema=GetDoctorDetailsInput,
            output_schema=GetDoctorDetailsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_doctor_details,
        ),
        RegisteredTool(
            name="get_doctor_availability",
            category="doctor",
            description="Retrieve recurring weekly schedule windows for a specific doctor.",
            activity_label="Checking doctor schedule...",
            input_schema=GetDoctorAvailabilityInput,
            output_schema=GetDoctorAvailabilityOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_doctor_availability,
        ),
    ]
