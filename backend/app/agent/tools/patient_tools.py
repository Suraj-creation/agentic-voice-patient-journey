from uuid import UUID

from pydantic import BaseModel, Field

from app.agent.policies import ActionRiskTier
from app.agent.tool_registry import RegisteredTool, ToolExecutionContext
from app.modules.auth.models import UserRole
from app.modules.patients.schemas import PatientUpdate
from app.modules.patients.service import PatientService

ALL_AUTHENTICATED_ROLES = (
    UserRole.PATIENT,
    UserRole.RECEPTIONIST,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


class GetPatientProfileInput(BaseModel):
    patient_id: UUID | None = None


class PatientProfileData(BaseModel):
    patient_id: str
    patient_code: str
    first_name: str
    last_name: str
    phone: str | None = None
    email: str | None = None
    preferred_language: str
    address: str | None = None


class GetPatientProfileOutput(BaseModel):
    summary: str
    profile: PatientProfileData


class UpdatePatientProfileInput(BaseModel):
    patient_id: UUID | None = None
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=32)
    preferred_language: str | None = Field(default=None, min_length=2, max_length=10)
    address: str | None = Field(default=None, max_length=500)


class UpdatePatientProfileOutput(BaseModel):
    summary: str
    profile: PatientProfileData


def _to_profile_data(patient) -> PatientProfileData:
    return PatientProfileData(
        patient_id=str(patient.id),
        patient_code=patient.patient_code,
        first_name=patient.first_name,
        last_name=patient.last_name,
        phone=patient.phone,
        email=patient.email,
        preferred_language=patient.preferred_language,
        address=patient.address,
    )


def _handle_get_patient_profile(
    ctx: ToolExecutionContext, args: GetPatientProfileInput
) -> GetPatientProfileOutput:
    patient = PatientService.resolve_patient_for_actor(
        ctx.db, actor=ctx.actor, requested_patient_id=args.patient_id
    )
    return GetPatientProfileOutput(
        summary=f"Retrieved profile for {patient.first_name} {patient.last_name}.",
        profile=_to_profile_data(patient),
    )


def _handle_update_patient_profile(
    ctx: ToolExecutionContext, args: UpdatePatientProfileInput
) -> UpdatePatientProfileOutput:
    update_fields: dict[str, str] = {}
    if args.first_name is not None:
        update_fields["first_name"] = args.first_name
    if args.last_name is not None:
        update_fields["last_name"] = args.last_name
    if args.phone is not None:
        update_fields["phone"] = args.phone
    if args.preferred_language is not None:
        update_fields["preferred_language"] = args.preferred_language
    if args.address is not None:
        update_fields["address"] = args.address
    payload = PatientUpdate(**update_fields)
    updated = PatientService.update_for_actor(
        ctx.db,
        patient_id=args.patient_id,
        actor=ctx.actor,
        payload=payload,
    )
    return UpdatePatientProfileOutput(
        summary=f"Updated profile settings for {updated.first_name} {updated.last_name}.",
        profile=_to_profile_data(updated),
    )


def build_patient_tools() -> list[RegisteredTool]:
    """Build RBAC-protected patient profile read and update tools."""
    return [
        RegisteredTool(
            name="get_patient_profile",
            category="patient",
            description="Retrieve the authenticated patient's profile and language preference.",
            activity_label="Retrieving your profile...",
            input_schema=GetPatientProfileInput,
            output_schema=GetPatientProfileOutput,
            risk_tier=ActionRiskTier.READ_LOW_RISK,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_get_patient_profile,
        ),
        RegisteredTool(
            name="update_patient_profile",
            category="patient",
            description=(
                "Update name, phone, preferred language, or address after explicit confirmation."
            ),
            activity_label="Updating patient profile...",
            input_schema=UpdatePatientProfileInput,
            output_schema=UpdatePatientProfileOutput,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=ALL_AUTHENTICATED_ROLES,
            handler=_handle_update_patient_profile,
        ),
    ]
