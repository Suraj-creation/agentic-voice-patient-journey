from uuid import UUID

from pydantic import BaseModel

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.core.exceptions import NotFoundError
from app.modules.auth.models import UserRole
from app.modules.queue.service import QueueService
from app.modules.visits.schemas import VisitCreate
from app.modules.visits.service import VisitService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class CheckInPatientInput(BaseModel):
    patient_id: UUID | None = None
    appointment_id: UUID | None = None
    journey_id: UUID | None = None
    doctor_id: UUID | None = None


class CheckInPatientOutput(BaseModel):
    summary: str
    visit_id: str
    visit_status: str
    check_in_at: str
    doctor_id: str | None = None


class GetQueuePositionInput(BaseModel):
    visit_id: UUID | None = None
    patient_id: UUID | None = None


class GetQueuePositionOutput(BaseModel):
    summary: str
    found: bool
    visit_id: str | None = None
    visit_status: str | None = None
    doctor_id: str | None = None
    ticket_code: str | None = None
    queue_status: str | None = None
    position_ahead: int | None = None
    estimated_wait_minutes: int | None = None
    wait_time_is_synthetic_estimate: bool = True
    wait_time_disclaimer: str | None = None


class GetEstimatedWaitTimeInput(BaseModel):
    visit_id: UUID | None = None
    patient_id: UUID | None = None


class GetEstimatedWaitTimeOutput(BaseModel):
    summary: str
    found: bool
    estimated_wait_minutes: int | None = None
    position_ahead: int | None = None
    wait_time_is_synthetic_estimate: bool = True
    wait_time_disclaimer: str | None = None


def _resolve_visit_for_queue(ctx: ToolExecutionContext, args) -> tuple[UUID | None, str | None]:
    if args.visit_id is not None:
        visit = VisitService.get_for_actor(ctx.db, visit_id=args.visit_id, actor=ctx.actor)
        return visit.id, visit.status.value
    visits = VisitService.list_for_actor(ctx.db, actor=ctx.actor, patient_id=args.patient_id)
    if not visits:
        return None, None
    return visits[0].id, visits[0].status.value


def _handle_check_in_patient(
    ctx: ToolExecutionContext, args: CheckInPatientInput
) -> CheckInPatientOutput:
    visit = VisitService.check_in(
        ctx.db,
        actor=ctx.actor,
        payload=VisitCreate(
            patient_id=args.patient_id,
            appointment_id=args.appointment_id,
            journey_id=args.journey_id or ctx.journey_id,
            doctor_id=args.doctor_id,
        ),
    )
    return CheckInPatientOutput(
        summary=f"Checked in for hospital visit ({visit.status.value}).",
        visit_id=str(visit.id),
        visit_status=visit.status.value,
        check_in_at=visit.check_in_at.isoformat(),
        doctor_id=str(visit.doctor_id) if visit.doctor_id else None,
    )


def _handle_get_queue_position(
    ctx: ToolExecutionContext, args: GetQueuePositionInput
) -> GetQueuePositionOutput:
    visit_id, visit_status = _resolve_visit_for_queue(ctx, args)
    if visit_id is None:
        return GetQueuePositionOutput(
            summary="No hospital visits found for this patient.",
            found=False,
        )
    try:
        pos = QueueService.get_position_for_visit(ctx.db, visit_id=visit_id, actor=ctx.actor)
    except NotFoundError:
        return GetQueuePositionOutput(
            summary="Checked in, awaiting queue ticket assignment by staff.",
            found=False,
            visit_id=str(visit_id),
            visit_status=visit_status,
        )

    visit = VisitService.get_for_actor(ctx.db, visit_id=visit_id, actor=ctx.actor)
    return GetQueuePositionOutput(
        summary=(
            f"Ticket {pos.queue_entry.ticket_code} is '{pos.queue_entry.status.value}' "
            f"with {pos.position_ahead} patient(s) ahead."
        ),
        found=True,
        visit_id=str(visit_id),
        visit_status=visit_status,
        doctor_id=str(visit.doctor_id) if visit.doctor_id else None,
        ticket_code=pos.queue_entry.ticket_code,
        queue_status=pos.queue_entry.status.value,
        position_ahead=pos.position_ahead,
        estimated_wait_minutes=pos.estimated_wait_minutes,
        wait_time_is_synthetic_estimate=pos.wait_time_is_synthetic_estimate,
        wait_time_disclaimer=pos.wait_time_disclaimer,
    )


def _handle_get_estimated_wait_time(
    ctx: ToolExecutionContext, args: GetEstimatedWaitTimeInput
) -> GetEstimatedWaitTimeOutput:
    pos = _handle_get_queue_position(
        ctx,
        GetQueuePositionInput(visit_id=args.visit_id, patient_id=args.patient_id),
    )
    if not pos.found:
        return GetEstimatedWaitTimeOutput(
            summary=pos.summary,
            found=False,
        )
    return GetEstimatedWaitTimeOutput(
        summary=(
            f"Simulated estimated wait is {pos.estimated_wait_minutes} minutes "
            f"({pos.position_ahead} ahead)."
        ),
        found=True,
        estimated_wait_minutes=pos.estimated_wait_minutes,
        position_ahead=pos.position_ahead,
        wait_time_is_synthetic_estimate=pos.wait_time_is_synthetic_estimate,
        wait_time_disclaimer=pos.wait_time_disclaimer,
    )


def build_queue_tools() -> list[RegisteredTool]:
    """Build hospital visit check-in, queue ticket position, and deterministic wait tools."""
    return [
        RegisteredTool(
            name="check_in_patient",
            category="queue",
            description="Check in a verified patient for a hospital visit.",
            activity_label="Checking in patient...",
            input_schema=CheckInPatientInput,
            output_schema=CheckInPatientOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_check_in_patient,
        ),
        RegisteredTool(
            name="get_queue_position",
            category="queue",
            description="Retrieve current department queue ticket and position ahead.",
            activity_label="Checking your queue position...",
            input_schema=GetQueuePositionInput,
            output_schema=GetQueuePositionOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_queue_position,
        ),
        RegisteredTool(
            name="get_estimated_wait_time",
            category="queue",
            description="Retrieve deterministic simulated wait time estimate for the queue.",
            activity_label="Checking estimated wait time...",
            input_schema=GetEstimatedWaitTimeInput,
            output_schema=GetEstimatedWaitTimeOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_estimated_wait_time,
        ),
    ]
