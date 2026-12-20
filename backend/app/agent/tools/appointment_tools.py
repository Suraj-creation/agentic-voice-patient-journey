from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.policies import ActionRiskTier
from app.agent.state import PendingActionDraft
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.core.exceptions import ConflictError, NotFoundError
from app.core.hospital_time import format_hospital, to_hospital
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.appointments.schemas import (
    AppointmentCreate,
    AppointmentRescheduleRequest,
)
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import UserRole
from app.modules.doctors.service import DoctorService
from app.modules.journeys.schemas import PatientJourneyCreate
from app.modules.journeys.service import JourneyService
from app.modules.patients.service import PatientService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class CheckAvailableSlotsInput(BaseModel):
    target_date: date
    doctor_id: UUID | None = None
    department_id: UUID | None = None
    search_days: int = Field(default=1, ge=1, le=30)
    reuse_upcoming_booking: bool = False


class SlotItem(BaseModel):
    doctor_id: str
    doctor_name: str
    department_id: str
    scheduled_at: str
    duration_minutes: int


class CheckAvailableSlotsOutput(BaseModel):
    summary: str
    target_date: str
    count: int
    slots: list[SlotItem]


class CreatePendingBookingInput(BaseModel):
    doctor_id: UUID
    scheduled_at: datetime
    journey_id: UUID | None = None
    duration_minutes: int = Field(default=30, gt=0, le=240)
    reason_for_visit: str | None = Field(default=None, max_length=500)


class CreatePendingBookingOutput(BaseModel):
    summary: str
    slot_available: bool
    requires_confirmation: bool
    pending_action: dict[str, Any] | None = None
    alternative_slots: list[SlotItem] = Field(default_factory=list)


class ConfirmAppointmentBookingInput(BaseModel):
    doctor_id: UUID
    scheduled_at: datetime
    journey_id: UUID | None = None
    duration_minutes: int = Field(default=30, gt=0, le=240)
    reason_for_visit: str | None = Field(default=None, max_length=500)
    patient_id: UUID | None = None


class AppointmentSummaryItem(BaseModel):
    appointment_id: str
    patient_id: str
    doctor_id: str
    doctor_name: str | None = None
    location: str | None = None
    journey_id: str | None = None
    scheduled_at: str
    duration_minutes: int
    status: str
    reason_for_visit: str | None = None


class ConfirmAppointmentBookingOutput(BaseModel):
    summary: str
    already_confirmed: bool = False
    appointment: AppointmentSummaryItem


class GetAppointmentDetailsInput(BaseModel):
    appointment_id: UUID


class GetAppointmentDetailsOutput(BaseModel):
    summary: str
    appointment: AppointmentSummaryItem


class GetPatientAppointmentsInput(BaseModel):
    patient_id: UUID | None = None
    doctor_id: UUID | None = None
    status_filter: AppointmentStatus | None = None


class GetPatientAppointmentsOutput(BaseModel):
    summary: str
    count: int
    appointments: list[AppointmentSummaryItem]


class RescheduleAppointmentInput(BaseModel):
    appointment_id: UUID
    new_scheduled_at: datetime
    new_doctor_id: UUID | None = None
    reason_for_visit: str | None = Field(default=None, max_length=500)


class RescheduleAppointmentOutput(BaseModel):
    summary: str
    appointment: AppointmentSummaryItem


class CancelAppointmentInput(BaseModel):
    appointment_id: UUID


class CancelAppointmentOutput(BaseModel):
    summary: str
    appointment: AppointmentSummaryItem


def _to_appointment_item(appt: Appointment) -> AppointmentSummaryItem:
    return AppointmentSummaryItem(
        appointment_id=str(appt.id),
        patient_id=str(appt.patient_id),
        doctor_id=str(appt.doctor_id),
        doctor_name=appt.doctor.full_name if appt.doctor is not None else None,
        location=appt.doctor.room if appt.doctor else None,
        journey_id=str(appt.journey_id) if appt.journey_id else None,
        scheduled_at=_normalize_utc(appt.scheduled_at).isoformat(),
        duration_minutes=appt.duration_minutes,
        status=appt.status.value,
        reason_for_visit=appt.reason_for_visit,
    )


def _handle_check_available_slots(
    ctx: ToolExecutionContext, args: CheckAvailableSlotsInput
) -> CheckAvailableSlotsOutput:
    through_date = args.target_date + timedelta(days=args.search_days - 1)
    if args.reuse_upcoming_booking and args.doctor_id and ctx.actor.role == UserRole.PATIENT:
        existing = next(
            (
                a
                for a in AppointmentService.list_for_actor(
                    ctx.db,
                    actor=ctx.actor,
                    doctor_id=args.doctor_id,
                    status_filter=AppointmentStatus.CONFIRMED,
                )
                if _normalize_utc(a.scheduled_at) > datetime.now(timezone.utc)
                and args.target_date <= to_hospital(a.scheduled_at).date() <= through_date
            ),
            None,
        )
        if existing and existing.doctor:
            return CheckAvailableSlotsOutput(
                summary="Found your existing appointment with this doctor.",
                target_date=args.target_date.isoformat(),
                count=1,
                slots=[
                    SlotItem(
                        doctor_id=str(existing.doctor_id),
                        doctor_name=existing.doctor.full_name,
                        department_id=str(existing.doctor.department_id),
                        scheduled_at=_normalize_utc(existing.scheduled_at).isoformat(),
                        duration_minutes=existing.duration_minutes,
                    )
                ],
            )
    slots = AppointmentService.get_available_slots(
        ctx.db,
        target_date=args.target_date,
        doctor_id=args.doctor_id,
        department_id=args.department_id,
        **({"through_date": through_date} if args.search_days > 1 else {}),
    )
    items = [
        SlotItem(
            doctor_id=str(s.doctor_id),
            doctor_name=s.doctor_name,
            department_id=str(s.department_id),
            scheduled_at=s.scheduled_at.isoformat(),
            duration_minutes=s.duration_minutes,
        )
        for s in slots
    ]
    return CheckAvailableSlotsOutput(
        summary=f"Found {len(items)} available slot(s) for {args.target_date.isoformat()}.",
        target_date=args.target_date.isoformat(),
        count=len(items),
        slots=items,
    )


def _handle_create_pending_booking(
    ctx: ToolExecutionContext, args: CreatePendingBookingInput
) -> CreatePendingBookingOutput:
    doctor = DoctorService.get_doctor(ctx.db, doctor_id=args.doctor_id)
    scheduled_utc = _normalize_utc(args.scheduled_at)
    target_date = to_hospital(scheduled_utc).date()  # slot lookup is by hospital-local date

    open_slots = AppointmentService.get_available_slots(
        ctx.db, target_date=target_date, doctor_id=doctor.id
    )
    matching = [s for s in open_slots if _normalize_utc(s.scheduled_at) == scheduled_utc]

    if not matching:
        alternatives = [
            SlotItem(
                doctor_id=str(s.doctor_id),
                doctor_name=s.doctor_name,
                department_id=str(s.department_id),
                scheduled_at=s.scheduled_at.isoformat(),
                duration_minutes=s.duration_minutes,
            )
            for s in open_slots[:5]
        ]
        return CreatePendingBookingOutput(
            summary=(
                f"{doctor.full_name} is unavailable at {format_hospital(scheduled_utc)}. "
                f"Found {len(alternatives)} alternative slot(s)."
            ),
            slot_available=False,
            requires_confirmation=False,
            pending_action=None,
            alternative_slots=alternatives,
        )

    draft = PendingActionDraft(
        action_type="BOOK_APPOINTMENT",
        doctor_id=doctor.id,
        doctor_name=doctor.full_name,
        department_id=doctor.department_id,
        scheduled_at_utc=scheduled_utc,
        duration_minutes=args.duration_minutes,
        reason_for_visit=args.reason_for_visit,
        alternative_slots=[],
    )
    return CreatePendingBookingOutput(
        summary=(
            f"{doctor.full_name} is available at {format_hospital(scheduled_utc)}. "
            "Awaiting explicit patient confirmation."
        ),
        slot_available=True,
        requires_confirmation=True,
        pending_action=draft.model_dump(mode="json"),
        alternative_slots=[],
    )


def _handle_confirm_appointment_booking(
    ctx: ToolExecutionContext, args: ConfirmAppointmentBookingInput
) -> ConfirmAppointmentBookingOutput:
    patient = PatientService.resolve_patient_for_actor(
        ctx.db, actor=ctx.actor, requested_patient_id=args.patient_id
    )
    scheduled_utc = _normalize_utc(args.scheduled_at)

    # Idempotency guard: prevent duplicate creation if the patient repeats confirmation.
    existing_own = ctx.db.scalar(
        select(Appointment).where(
            Appointment.patient_id == patient.id,
            Appointment.doctor_id == args.doctor_id,
            Appointment.scheduled_at == scheduled_utc,
            Appointment.status != AppointmentStatus.CANCELLED,
        )
    )
    if existing_own is not None:
        return ConfirmAppointmentBookingOutput(
            summary="Appointment is already confirmed for this time slot.",
            already_confirmed=True,
            appointment=_to_appointment_item(existing_own),
        )

    target_journey_id = args.journey_id or ctx.journey_id
    if target_journey_id is None and ctx.actor.role == UserRole.PATIENT:
        try:
            current = JourneyService.get_current_journey(
                ctx.db, actor=ctx.actor, patient_id=patient.id
            )
        except NotFoundError:
            current = JourneyService.create_journey(
                ctx.db,
                actor=ctx.actor,
                payload=PatientJourneyCreate(
                    patient_id=patient.id,
                    preferred_language=ctx.requested_language,
                ),
            )
        target_journey_id = current.id

    try:
        appt = AppointmentService.book_appointment(
            ctx.db,
            actor=ctx.actor,
            payload=AppointmentCreate(
                patient_id=args.patient_id,
                doctor_id=args.doctor_id,
                journey_id=target_journey_id,
                scheduled_at=scheduled_utc,
                duration_minutes=args.duration_minutes,
                reason_for_visit=args.reason_for_visit,
            ),
        )
    except ConflictError:
        raise

    return ConfirmAppointmentBookingOutput(
        summary=f"Confirmed appointment at {format_hospital(scheduled_utc)}.",
        already_confirmed=False,
        appointment=_to_appointment_item(appt),
    )


def _handle_get_appointment_details(
    ctx: ToolExecutionContext, args: GetAppointmentDetailsInput
) -> GetAppointmentDetailsOutput:
    appt = AppointmentService.get_for_actor(
        ctx.db, appointment_id=args.appointment_id, actor=ctx.actor
    )
    return GetAppointmentDetailsOutput(
        summary=f"Appointment {appt.id} is '{appt.status.value}'.",
        appointment=_to_appointment_item(appt),
    )


def _handle_get_patient_appointments(
    ctx: ToolExecutionContext, args: GetPatientAppointmentsInput
) -> GetPatientAppointmentsOutput:
    items = AppointmentService.list_for_actor(
        ctx.db,
        actor=ctx.actor,
        patient_id=args.patient_id,
        doctor_id=args.doctor_id,
        status_filter=args.status_filter,
    )
    mapped = [_to_appointment_item(a) for a in items]
    return GetPatientAppointmentsOutput(
        summary=f"Retrieved {len(mapped)} appointment(s).",
        count=len(mapped),
        appointments=mapped,
    )


def _handle_reschedule_appointment(
    ctx: ToolExecutionContext, args: RescheduleAppointmentInput
) -> RescheduleAppointmentOutput:
    updated = AppointmentService.reschedule_appointment(
        ctx.db,
        appointment_id=args.appointment_id,
        actor=ctx.actor,
        payload=AppointmentRescheduleRequest(
            new_scheduled_at=args.new_scheduled_at,
            new_doctor_id=args.new_doctor_id,
            reason_for_visit=args.reason_for_visit,
        ),
    )
    return RescheduleAppointmentOutput(
        summary=f"Rescheduled appointment to {format_hospital(updated.scheduled_at)}.",
        appointment=_to_appointment_item(updated),
    )


def _handle_cancel_appointment(
    ctx: ToolExecutionContext, args: CancelAppointmentInput
) -> CancelAppointmentOutput:
    cancelled = AppointmentService.cancel_appointment(
        ctx.db, appointment_id=args.appointment_id, actor=ctx.actor
    )
    return CancelAppointmentOutput(
        summary=f"Cancelled appointment {cancelled.id}.",
        appointment=_to_appointment_item(cancelled),
    )


def build_appointment_tools() -> list[RegisteredTool]:
    """Build slot checking, pending proposal preparation, and transactional booking tools."""
    return [
        RegisteredTool(
            name="check_available_slots",
            category="appointment",
            description="Check real-time open appointment slots for a date, doctor, or dept.",
            activity_label="Checking availability...",
            input_schema=CheckAvailableSlotsInput,
            output_schema=CheckAvailableSlotsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_check_available_slots,
        ),
        RegisteredTool(
            name="create_pending_booking",
            category="appointment",
            description=(
                "Validate a requested doctor slot and stage a pending booking confirmation "
                "without writing the appointment to the database."
            ),
            activity_label="Preparing appointment confirmation...",
            input_schema=CreatePendingBookingInput,
            output_schema=CreatePendingBookingOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_create_pending_booking,
        ),
        RegisteredTool(
            name="confirm_appointment_booking",
            category="appointment",
            description=(
                "Execute validated appointment booking inside a DB transaction after explicit "
                "patient confirmation."
            ),
            activity_label="Confirming appointment...",
            input_schema=ConfirmAppointmentBookingInput,
            output_schema=ConfirmAppointmentBookingOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_confirm_appointment_booking,
        ),
        RegisteredTool(
            name="get_appointment_details",
            category="appointment",
            description="Get details for one appointment by appointment ID.",
            activity_label="Retrieving appointment details...",
            input_schema=GetAppointmentDetailsInput,
            output_schema=GetAppointmentDetailsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_appointment_details,
        ),
        RegisteredTool(
            name="get_patient_appointments",
            category="appointment",
            description="List appointments belonging to the authenticated patient.",
            activity_label="Retrieving your appointments...",
            input_schema=GetPatientAppointmentsInput,
            output_schema=GetPatientAppointmentsOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_patient_appointments,
        ),
        RegisteredTool(
            name="reschedule_appointment",
            category="appointment",
            description="Reschedule an existing appointment after explicit confirmation.",
            activity_label="Rescheduling appointment...",
            input_schema=RescheduleAppointmentInput,
            output_schema=RescheduleAppointmentOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_reschedule_appointment,
        ),
        RegisteredTool(
            name="cancel_appointment",
            category="appointment",
            description="Cancel an existing appointment after explicit confirmation.",
            activity_label="Cancelling appointment...",
            input_schema=CancelAppointmentInput,
            output_schema=CancelAppointmentOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_cancel_appointment,
        ),
    ]
