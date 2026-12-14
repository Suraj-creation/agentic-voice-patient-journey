from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.registrations.models import VerificationStatus
from app.modules.registrations.schemas import RegistrationCreate, RegistrationVerifyRequest
from app.modules.registrations.service import RegistrationService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetRegistrationStatusInput(BaseModel):
    patient_id: UUID | None = None


class GetRegistrationStatusOutput(BaseModel):
    summary: str
    found: bool
    registration_id: str | None = None
    verification_status: str
    rejection_reason: str | None = None
    submitted_at: str | None = None


class SubmitRegistrationInput(BaseModel):
    patient_id: UUID | None = None
    journey_id: UUID | None = None
    submitted_info: dict[str, Any] = Field(default_factory=dict)


class SubmitRegistrationOutput(BaseModel):
    summary: str
    registration_id: str
    verification_status: str


class VerifyRegistrationInput(BaseModel):
    registration_id: UUID
    verification_status: VerificationStatus
    rejection_reason: str | None = Field(default=None, max_length=500)


class VerifyRegistrationOutput(BaseModel):
    summary: str
    registration_id: str
    verification_status: str
    verified_at: str | None = None


def _handle_get_registration_status(
    ctx: ToolExecutionContext, args: GetRegistrationStatusInput
) -> GetRegistrationStatusOutput:
    regs = RegistrationService.list_for_actor(
        ctx.db, actor=ctx.actor, patient_id=args.patient_id
    )
    if not regs:
        return GetRegistrationStatusOutput(
            summary="No registration submission found yet.",
            found=False,
            verification_status="not_submitted",
        )
    latest = regs[0]
    return GetRegistrationStatusOutput(
        summary=f"Latest registration status is '{latest.verification_status.value}'.",
        found=True,
        registration_id=str(latest.id),
        verification_status=latest.verification_status.value,
        rejection_reason=latest.rejection_reason,
        submitted_at=latest.created_at.isoformat(),
    )


def _handle_submit_registration(
    ctx: ToolExecutionContext, args: SubmitRegistrationInput
) -> SubmitRegistrationOutput:
    reg = RegistrationService.submit_registration(
        ctx.db,
        actor=ctx.actor,
        payload=RegistrationCreate(
            patient_id=args.patient_id,
            journey_id=args.journey_id or ctx.journey_id,
            submitted_info=args.submitted_info,
        ),
    )
    return SubmitRegistrationOutput(
        summary="Registration submitted and awaiting hospital staff verification.",
        registration_id=str(reg.id),
        verification_status=reg.verification_status.value,
    )


def _handle_verify_registration(
    ctx: ToolExecutionContext, args: VerifyRegistrationInput
) -> VerifyRegistrationOutput:
    reg = RegistrationService.verify_registration(
        ctx.db,
        registration_id=args.registration_id,
        staff_user=ctx.actor,
        payload=RegistrationVerifyRequest(
            verification_status=args.verification_status,
            rejection_reason=args.rejection_reason,
        ),
    )
    return VerifyRegistrationOutput(
        summary=f"Registration {reg.id} marked as '{reg.verification_status.value}'.",
        registration_id=str(reg.id),
        verification_status=reg.verification_status.value,
        verified_at=reg.verified_at.isoformat() if reg.verified_at else None,
    )


def build_registration_tools() -> list[RegisteredTool]:
    """Build patient registration status, submission, and staff verification tools."""
    return [
        RegisteredTool(
            name="get_registration_status",
            category="registration",
            description="Check the verification status of the patient's registration.",
            activity_label="Checking registration status...",
            input_schema=GetRegistrationStatusInput,
            output_schema=GetRegistrationStatusOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_registration_status,
        ),
        RegisteredTool(
            name="submit_registration",
            category="registration",
            description="Submit patient registration details after explicit confirmation.",
            activity_label="Submitting registration...",
            input_schema=SubmitRegistrationInput,
            output_schema=SubmitRegistrationOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_submit_registration,
        ),
        RegisteredTool(
            name="verify_registration",
            category="registration",
            description="Approve or reject a patient registration (receptionist/admin only).",
            activity_label="Verifying registration...",
            input_schema=VerifyRegistrationInput,
            output_schema=VerifyRegistrationOutput,
            risk_tier=ActionRiskTier.STAFF_ONLY,
            allowed_roles=(UserRole.RECEPTIONIST, UserRole.ADMIN),
            handler=_handle_verify_registration,
        ),
    ]
