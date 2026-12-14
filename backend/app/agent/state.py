from datetime import datetime
from typing import Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field

ApprovalLifecycle = Literal[
    "none",
    "awaiting_confirmation",
    "confirmed",
    "rejected",
    "executed",
    "failed",
    "expired",
]


class PendingActionDraft(BaseModel):
    """Structured draft for a consequential action awaiting patient confirmation."""

    action_type: Literal[
        "BOOK_APPOINTMENT",
        "RESCHEDULE_APPOINTMENT",
        "CANCEL_APPOINTMENT",
        "SUBMIT_REGISTRATION",
        "CHECK_IN_VISIT",
        "UPDATE_PATIENT_PROFILE",
    ]
    appointment_id: UUID | None = None
    doctor_id: UUID | None = None
    doctor_name: str | None = None
    department_id: UUID | None = None
    scheduled_at_utc: datetime | None = None
    display_time_ist: str | None = None
    duration_minutes: int = 30
    reason_for_visit: str | None = None
    alternative_slots: list[dict[str, Any]] = Field(default_factory=list)


class ToolExecutionRecord(BaseModel):
    """Audit record of a single validated backend tool execution."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    success: bool
    summary: str
    output: Any = None
    error: str | None = None


class AgentState(TypedDict):
    """Bounded stateful representation of one patient agent turn / checkpoint."""

    # Authenticated anchors (always resolved by backend, never editable by LLM)
    user_id: str
    patient_id: str
    conversation_id: str
    journey_id: str | None
    current_journey_stage: str | None
    conversation_language: Literal["en", "hi", "kn", "bn", "es"]

    # Planning & subtask decomposition
    user_input: str
    normalized_english_input: str
    current_intent: str | None
    current_task: str | None
    extracted_entities: dict[str, Any]
    remaining_subtasks: list[str]
    step_count: int
    max_steps: int

    # Observation & execution tracking
    executed_tools: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    activity_status: list[str]
    last_successful_operation: str | None
    last_error: str | None

    # Human-in-the-loop approval state
    pending_action: dict[str, Any] | None
    pending_proposal_id: str | None
    approval_status: ApprovalLifecycle
    needs_clarification: bool
    clarification_prompt: str | None
    safety_flagged: bool
    final_response: str | None


def create_initial_agent_state(
    *,
    user_id: UUID,
    patient_id: UUID,
    conversation_id: UUID,
    journey_id: UUID | None,
    current_journey_stage: str | None,
    conversation_language: Literal["en", "hi", "kn", "bn", "es"],
    user_input: str,
    normalized_english_input: str,
    max_steps: int = 6,
) -> AgentState:
    """Create a fresh bounded AgentState seeded from verified backend identity."""
    return AgentState(
        user_id=str(user_id),
        patient_id=str(patient_id),
        conversation_id=str(conversation_id),
        journey_id=str(journey_id) if journey_id else None,
        current_journey_stage=current_journey_stage,
        conversation_language=conversation_language,
        user_input=user_input,
        normalized_english_input=normalized_english_input,
        current_intent=None,
        current_task=None,
        extracted_entities={},
        remaining_subtasks=[],
        step_count=0,
        max_steps=max_steps,
        executed_tools=[],
        tool_results=[],
        activity_status=[],
        last_successful_operation=None,
        last_error=None,
        pending_action=None,
        pending_proposal_id=None,
        approval_status="none",
        needs_clarification=False,
        clarification_prompt=None,
        safety_flagged=False,
        final_response=None,
    )
