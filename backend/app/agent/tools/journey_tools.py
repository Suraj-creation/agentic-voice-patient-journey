from uuid import UUID

from pydantic import BaseModel

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.core.exceptions import NotFoundError
from app.modules.auth.models import UserRole
from app.modules.journeys.service import JourneyService
from app.modules.patients.service import PatientService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetPatientJourneyInput(BaseModel):
    journey_id: UUID | None = None
    patient_id: UUID | None = None


class GetPatientJourneyOutput(BaseModel):
    summary: str
    found: bool
    journey_id: str | None = None
    current_stage: str | None = None
    status: str | None = None
    interruption_reason: str | None = None


def _handle_get_patient_journey(
    ctx: ToolExecutionContext, args: GetPatientJourneyInput
) -> GetPatientJourneyOutput:
    target_journey_id = args.journey_id or ctx.journey_id
    # Verify patient access guard before loading journey when patient_id is provided.
    if args.patient_id is not None:
        PatientService.resolve_patient_for_actor(
            ctx.db, actor=ctx.actor, requested_patient_id=args.patient_id
        )

    try:
        journey = (
            JourneyService.get_for_actor(
                ctx.db, journey_id=target_journey_id, actor=ctx.actor
            )
            if target_journey_id is not None
            else JourneyService.get_current_journey(
                ctx.db, actor=ctx.actor, patient_id=args.patient_id
            )
        )
    except NotFoundError:
        return GetPatientJourneyOutput(
            summary="No active hospital journey found yet.",
            found=False,
        )

    return GetPatientJourneyOutput(
        summary=f"Current journey is at stage '{journey.current_stage.value}' "
        f"({journey.status.value}).",
        found=True,
        journey_id=str(journey.id),
        current_stage=journey.current_stage.value,
        status=journey.status.value,
        interruption_reason=journey.interruption_reason,
    )


def build_journey_tools() -> list[RegisteredTool]:
    """Build patient journey lookup tools."""
    return [
        RegisteredTool(
            name="get_patient_journey",
            category="journey",
            description="Retrieve the patient's current hospital journey stage and status.",
            activity_label="Retrieving your journey information...",
            input_schema=GetPatientJourneyInput,
            output_schema=GetPatientJourneyOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_patient_journey,
        ),
    ]
