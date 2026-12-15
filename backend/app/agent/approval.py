from datetime import timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.memory import AgentMemoryStore
from app.agent.tool_registry import ToolExecutionContext
from app.agent.tools import get_default_tool_registry
from app.agent.tools.appointment_tools import (
    CancelAppointmentInput,
    ConfirmAppointmentBookingInput,
    RescheduleAppointmentInput,
)
from app.agent.tools.patient_tools import UpdatePatientProfileInput
from app.agent.tools.queue_tools import CheckInPatientInput
from app.agent.tools.registration_tools import SubmitRegistrationInput
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationDomainError,
)
from app.db.base import utc_now
from app.modules.ai_assistant.models import (
    AIActionProposal,
    AIConversation,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User, UserRole
from app.modules.doctors.models import Doctor
from app.modules.journeys.models import JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService

_ACTION_TOOL_AND_SCHEMA: dict[ProposalActionType, tuple[str, type[BaseModel]]] = {
    ProposalActionType.BOOK_APPOINTMENT: (
        "confirm_appointment_booking",
        ConfirmAppointmentBookingInput,
    ),
    ProposalActionType.RESCHEDULE_APPOINTMENT: (
        "reschedule_appointment",
        RescheduleAppointmentInput,
    ),
    ProposalActionType.CANCEL_APPOINTMENT: (
        "cancel_appointment",
        CancelAppointmentInput,
    ),
    ProposalActionType.SUBMIT_REGISTRATION: (
        "submit_registration",
        SubmitRegistrationInput,
    ),
    ProposalActionType.CHECK_IN_VISIT: (
        "check_in_patient",
        CheckInPatientInput,
    ),
    ProposalActionType.UPDATE_PATIENT_PROFILE: (
        "update_patient_profile",
        UpdatePatientProfileInput,
    ),
}


class ApprovalManager:
    """Central human-in-the-loop approval coordinator for consequential agent actions."""

    @staticmethod
    def get_active_pending(
        db: Session, *, conversation_id: UUID, actor: User
    ) -> AIActionProposal | None:
        """Load the latest non-expired pending proposal, marking expired ones cleanly."""
        proposal = db.scalar(
            select(AIActionProposal)
            .where(
                AIActionProposal.conversation_id == conversation_id,
                AIActionProposal.user_id == actor.id,
                AIActionProposal.status == ProposalStatus.PENDING,
            )
            .order_by(AIActionProposal.created_at.desc())
        )
        if proposal is None:
            return None

        exp = proposal.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= utc_now():
            proposal.status = ProposalStatus.EXPIRED
            db.flush()
            return None
        return proposal

    @staticmethod
    def validate_payload_for_action(
        action_type: ProposalActionType, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Validate draft payload strictly against the target backend tool schema."""
        if action_type not in _ACTION_TOOL_AND_SCHEMA:
            raise ValidationDomainError(f"Unsupported proposal action type: {action_type}")
        _, schema_cls = _ACTION_TOOL_AND_SCHEMA[action_type]
        validated = schema_cls.model_validate(payload)
        return validated.model_dump(mode="json")

    @staticmethod
    def proposal_to_pending_dict(db: Session, proposal: AIActionProposal) -> dict[str, Any]:
        """Convert a DB AIActionProposal row into normalized AgentState pending_action."""
        payload = dict(proposal.payload_json or {})
        doc_id = payload.get("doctor_id") or payload.get("new_doctor_id")
        doc_name: str | None = None
        if not doc_id and payload.get("appointment_id"):
            appt = db.get(Appointment, UUID(str(payload["appointment_id"])))
            if appt is not None:
                doc_id = str(appt.doctor_id)
                if not payload.get("scheduled_at"):
                    payload["scheduled_at"] = appt.scheduled_at.isoformat()
        if doc_id:
            doc = db.get(Doctor, UUID(str(doc_id)))
            if doc is not None:
                doc_name = doc.full_name

        scheduled_val = payload.get("scheduled_at") or payload.get("new_scheduled_at")
        return {
            "action_type": proposal.action_type.value,
            "appointment_id": payload.get("appointment_id"),
            "doctor_id": str(doc_id) if doc_id else None,
            "doctor_name": doc_name,
            "scheduled_at_utc": scheduled_val,
            "duration_minutes": payload.get("duration_minutes", 30),
            "reason_for_visit": payload.get("reason_for_visit"),
            "payload": payload,
        }

    @staticmethod
    def _record_journey_audit(
        db: Session,
        *,
        proposal: AIActionProposal,
        actor: User,
        event_type: str,
        notes: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if proposal.journey_id is None:
            return
        journey = db.get(PatientJourney, proposal.journey_id)
        if journey is None:
            return
        JourneyService.record_audit_event(
            db,
            journey=journey,
            event_type=event_type,
            trigger_source=(
                JourneyTriggerSource.PATIENT_ACTION
                if actor.role == UserRole.PATIENT
                else JourneyTriggerSource.STAFF_ACTION
            ),
            actor=actor,
            notes=notes,
            metadata=metadata or {"proposal_id": str(proposal.id)},
        )

    @staticmethod
    def execute_proposal(db: Session, *, proposal_id: UUID, actor: User) -> AIActionProposal:
        """Execute a pending human-approved proposal through the controlled tool registry."""
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only authenticated patients can confirm patient actions.")

        proposal = db.get(AIActionProposal, proposal_id)
        if proposal is None:
            raise NotFoundError("Action proposal not found.")
        if proposal.user_id != actor.id:
            raise ForbiddenError("You do not have permission to confirm this action.")
        if proposal.status != ProposalStatus.PENDING:
            raise ConflictError(
                f"Action proposal has already been processed (status: {proposal.status.value})."
            )

        expires_at = proposal.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= utc_now():
            proposal.status = ProposalStatus.EXPIRED
            AgentMemoryStore.sync_proposal_resolution(
                db, conversation_id=proposal.conversation_id, approval_status="expired"
            )
            db.commit()
            raise ValidationDomainError("This action proposal has expired; please request again.")

        if proposal.action_type not in _ACTION_TOOL_AND_SCHEMA:
            raise ValidationDomainError("Unsupported proposal action type.")
        tool_name, _schema_cls = _ACTION_TOOL_AND_SCHEMA[proposal.action_type]

        registry = get_default_tool_registry()
        ctx = ToolExecutionContext(
            db=db,
            actor=actor,
            conversation_id=proposal.conversation_id,
            journey_id=proposal.journey_id,
            explicit_approval_granted=True,
        )

        try:
            result = registry.execute(
                tool_name,
                raw_args=dict(proposal.payload_json or {}),
                ctx=ctx,
                raise_on_forbidden=True,
            )
            if not result.success:
                if result.error_type == "ConflictError":
                    raise ConflictError(result.error or "Requested operation conflicted.")
                raise ValidationDomainError(result.error or "Action validation failed.")
        except (ValidationError, ValidationDomainError, ConflictError) as exc:
            proposal.status = ProposalStatus.FAILED
            proposal.execution_result_json = {"error": str(exc)}
            ApprovalManager._record_journey_audit(
                db,
                proposal=proposal,
                actor=actor,
                event_type="agent_approval_failed",
                notes=f"Approved {proposal.action_type.value} failed: {exc}",
                metadata={"proposal_id": str(proposal.id), "error": str(exc)},
            )
            AgentMemoryStore.sync_proposal_resolution(
                db, conversation_id=proposal.conversation_id, approval_status="failed"
            )
            db.commit()
            raise

        exec_data = dict(result.data) if isinstance(result.data, dict) else {}
        if "appointment" in exec_data and isinstance(exec_data["appointment"], dict):
            exec_data = {**exec_data, **exec_data["appointment"]}
        proposal.status = ProposalStatus.EXECUTED
        proposal.execution_result_json = exec_data
        ApprovalManager._record_journey_audit(
            db,
            proposal=proposal,
            actor=actor,
            event_type="agent_approval_executed",
            notes=f"Executed human-approved {proposal.action_type.value}.",
            metadata={"proposal_id": str(proposal.id), "tool": tool_name},
        )
        new_stage = (
            "APPOINTMENT" if proposal.action_type == ProposalActionType.BOOK_APPOINTMENT else None
        )
        # The booking may have created the patient's journey: bind it to the conversation.
        booked_journey = UUID(str(exec_data["journey_id"])) if exec_data.get("journey_id") else None
        conv = db.get(AIConversation, proposal.conversation_id)
        if booked_journey is not None and conv is not None and conv.journey_id is None:
            conv.journey_id = booked_journey
        AgentMemoryStore.sync_proposal_resolution(
            db,
            conversation_id=proposal.conversation_id,
            approval_status="executed",
            last_successful_operation=tool_name,
            current_journey_stage=new_stage,
            journey_id=booked_journey,
        )
        db.commit()
        db.refresh(proposal)
        return proposal

    @staticmethod
    def reject_proposal(db: Session, *, proposal_id: UUID, actor: User) -> AIActionProposal:
        """Reject a pending human-in-the-loop proposal cleanly without executing writes."""
        if actor.role != UserRole.PATIENT:
            raise ForbiddenError("Only authenticated patients can reject patient actions.")

        proposal = db.get(AIActionProposal, proposal_id)
        if proposal is None:
            raise NotFoundError("Action proposal not found.")
        if proposal.user_id != actor.id:
            raise ForbiddenError("You do not have permission to reject this action.")
        if proposal.status != ProposalStatus.PENDING:
            raise ConflictError(
                f"Action proposal has already been processed (status: {proposal.status.value})."
            )

        proposal.status = ProposalStatus.REJECTED
        ApprovalManager._record_journey_audit(
            db,
            proposal=proposal,
            actor=actor,
            event_type="agent_approval_rejected",
            notes=f"Patient declined {proposal.action_type.value}.",
            metadata={"proposal_id": str(proposal.id)},
        )
        AgentMemoryStore.sync_proposal_resolution(
            db, conversation_id=proposal.conversation_id, approval_status="rejected"
        )
        db.commit()
        db.refresh(proposal)
        return proposal
