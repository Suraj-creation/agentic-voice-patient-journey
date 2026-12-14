from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.core.dependencies import STAFF_ROLES
from app.modules.auth.models import UserRole
from app.modules.followups.models import FollowUpStatus
from app.modules.followups.schemas import FollowUpCreate
from app.modules.followups.service import FollowUpService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetFollowUpScheduleInput(BaseModel):
    patient_id: UUID | None = None


class FollowUpItem(BaseModel):
    follow_up_id: str
    visit_id: str
    scheduled_date: str
    status: str
    notes: str | None = None


class GetFollowUpScheduleOutput(BaseModel):
    summary: str
    count: int
    follow_ups: list[FollowUpItem]


class ScheduleFollowUpInput(BaseModel):
    patient_id: UUID
    visit_id: UUID
    scheduled_date: date
    notes: str | None = Field(default=None, max_length=500)


class ScheduleFollowUpOutput(BaseModel):
    summary: str
    follow_up: FollowUpItem


def _handle_get_followup_schedule(
    ctx: ToolExecutionContext, args: GetFollowUpScheduleInput
) -> GetFollowUpScheduleOutput:
    items = FollowUpService.list_for_actor(
        ctx.db, actor=ctx.actor, patient_id=args.patient_id
    )
    mapped = [
        FollowUpItem(
            follow_up_id=str(f.id),
            visit_id=str(f.visit_id),
            scheduled_date=f.scheduled_date.isoformat(),
            status=f.status.value,
            notes=f.notes,
        )
        for f in items
    ]
    return GetFollowUpScheduleOutput(
        summary=f"Retrieved {len(mapped)} follow-up record(s).",
        count=len(mapped),
        follow_ups=mapped,
    )


def _handle_schedule_followup(
    ctx: ToolExecutionContext, args: ScheduleFollowUpInput
) -> ScheduleFollowUpOutput:
    created = FollowUpService.schedule_follow_up(
        ctx.db,
        payload=FollowUpCreate(
            patient_id=args.patient_id,
            visit_id=args.visit_id,
            scheduled_date=args.scheduled_date,
            status=FollowUpStatus.SCHEDULED,
            notes=args.notes,
        ),
        actor=ctx.actor,
    )
    return ScheduleFollowUpOutput(
        summary=f"Scheduled follow-up for {created.scheduled_date.isoformat()}.",
        follow_up=FollowUpItem(
            follow_up_id=str(created.id),
            visit_id=str(created.visit_id),
            scheduled_date=created.scheduled_date.isoformat(),
            status=created.status.value,
            notes=created.notes,
        ),
    )


def build_followup_tools() -> list[RegisteredTool]:
    """Build post-visit follow-up read and staff scheduling tools."""
    return [
        RegisteredTool(
            name="get_followup_schedule",
            category="followup",
            description="Retrieve follow-up schedule and dates for the authenticated patient.",
            activity_label="Retrieving follow-up schedule...",
            input_schema=GetFollowUpScheduleInput,
            output_schema=GetFollowUpScheduleOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_followup_schedule,
        ),
        RegisteredTool(
            name="schedule_followup",
            category="followup",
            description="Schedule a post-visit follow-up appointment (staff only).",
            activity_label="Scheduling follow-up...",
            input_schema=ScheduleFollowUpInput,
            output_schema=ScheduleFollowUpOutput,
            risk_tier=ActionRiskTier.STAFF_ONLY,
            allowed_roles=STAFF_ROLES,
            handler=_handle_schedule_followup,
        ),
    ]
