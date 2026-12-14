from uuid import UUID

from pydantic import BaseModel

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.core.exceptions import NotFoundError
from app.modules.auth.models import UserRole
from app.modules.discharge.service import DischargeService
from app.modules.visits.service import VisitService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetDischargeInformationInput(BaseModel):
    visit_id: UUID | None = None
    patient_id: UUID | None = None


class GetDischargeInformationOutput(BaseModel):
    summary: str
    found: bool
    discharge_id: str | None = None
    visit_id: str | None = None
    approval_status: str | None = None
    discharged_at: str | None = None
    approved_at: str | None = None


class RetrieveApprovedDischargeInput(BaseModel):
    visit_id: UUID | None = None
    patient_id: UUID | None = None
    requested_language: str | None = None


class RetrieveApprovedDischargeOutput(BaseModel):
    summary: str
    found: bool
    discharge_id: str | None = None
    visit_id: str | None = None
    is_clinically_approved: bool = False
    approval_status: str | None = None
    source_language: str | None = None
    requested_language: str | None = None
    translation_approved: bool = False
    instructions_text: str | None = None
    clinical_notice: str | None = None


def _resolve_latest_visit_id(
    ctx: ToolExecutionContext, *, visit_id: UUID | None, patient_id: UUID | None
) -> UUID | None:
    if visit_id is not None:
        return visit_id
    visits = VisitService.list_for_actor(ctx.db, actor=ctx.actor, patient_id=patient_id)
    if not visits:
        return None
    return visits[0].id


def _handle_get_discharge_information(
    ctx: ToolExecutionContext, args: GetDischargeInformationInput
) -> GetDischargeInformationOutput:
    target_visit_id = _resolve_latest_visit_id(
        ctx, visit_id=args.visit_id, patient_id=args.patient_id
    )
    if target_visit_id is None:
        return GetDischargeInformationOutput(
            summary="No hospital visits found.",
            found=False,
        )
    try:
        discharge = DischargeService.get_by_visit_for_actor(
            ctx.db, visit_id=target_visit_id, actor=ctx.actor
        )
    except NotFoundError:
        return GetDischargeInformationOutput(
            summary="No discharge record found for this visit.",
            found=False,
            visit_id=str(target_visit_id),
        )

    return GetDischargeInformationOutput(
        summary=f"Discharge status is '{discharge.approval_status.value}'.",
        found=True,
        discharge_id=str(discharge.id),
        visit_id=str(discharge.visit_id),
        approval_status=discharge.approval_status.value,
        discharged_at=discharge.discharged_at.isoformat() if discharge.discharged_at else None,
        approved_at=discharge.approved_at.isoformat() if discharge.approved_at else None,
    )


def _handle_retrieve_approved_discharge_instructions(
    ctx: ToolExecutionContext, args: RetrieveApprovedDischargeInput
) -> RetrieveApprovedDischargeOutput:
    target_visit_id = _resolve_latest_visit_id(
        ctx, visit_id=args.visit_id, patient_id=args.patient_id
    )
    if target_visit_id is None:
        return RetrieveApprovedDischargeOutput(
            summary="No hospital visits found.",
            found=False,
        )
    try:
        localized = DischargeService.get_localized_by_visit_for_actor(
            ctx.db,
            visit_id=target_visit_id,
            actor=ctx.actor,
            requested_language=args.requested_language or ctx.requested_language,
        )
    except NotFoundError:
        return RetrieveApprovedDischargeOutput(
            summary="No discharge record found for this visit.",
            found=False,
            visit_id=str(target_visit_id),
        )

    return RetrieveApprovedDischargeOutput(
        summary=(
            "Retrieved clinician-approved discharge instructions."
            if localized.is_clinically_approved
            else "Discharge record is awaiting clinical approval."
        ),
        found=True,
        discharge_id=str(localized.discharge_id),
        visit_id=str(localized.visit_id),
        is_clinically_approved=localized.is_clinically_approved,
        approval_status=localized.approval_status.value,
        source_language=localized.source_language,
        requested_language=localized.requested_language,
        translation_approved=localized.translation_approved,
        instructions_text=(
            localized.instructions_text if localized.is_clinically_approved else None
        ),
        clinical_notice=localized.clinical_notice,
    )


def build_discharge_tools() -> list[RegisteredTool]:
    """Build RBAC and translation-safety protected discharge lookup tools."""
    return [
        RegisteredTool(
            name="get_discharge_information",
            category="discharge",
            description="Check discharge metadata and clinical approval status for a visit.",
            activity_label="Checking discharge status...",
            input_schema=GetDischargeInformationInput,
            output_schema=GetDischargeInformationOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_discharge_information,
        ),
        RegisteredTool(
            name="retrieve_approved_discharge_instructions",
            category="discharge",
            description=(
                "Retrieve clinician-approved discharge instructions without auto-translating "
                "unapproved text."
            ),
            activity_label="Retrieving discharge instructions...",
            input_schema=RetrieveApprovedDischargeInput,
            output_schema=RetrieveApprovedDischargeOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_retrieve_approved_discharge_instructions,
        ),
    ]
