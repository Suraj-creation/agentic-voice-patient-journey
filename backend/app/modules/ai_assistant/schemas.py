from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.modules.ai_assistant.models import (
    ConversationStatus,
    MessageSender,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.rag.schemas import SourceCitation


class ConversationCreateRequest(BaseModel):
    journey_id: UUID | None = None
    language: str | None = Field(default=None, min_length=2, max_length=10)


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    patient_id: UUID
    journey_id: UUID | None
    language: str
    status: ConversationStatus
    created_at: datetime
    updated_at: datetime
    unread_care_messages: int = 0


class ChatMessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, min_length=2, max_length=10)
    channel: Literal["text", "voice"] = "text"  # for tracing only; never changes behaviour


class ActionProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    message_id: UUID
    journey_id: UUID | None
    action_type: ProposalActionType
    summary: str
    payload_json: dict[str, Any]
    status: ProposalStatus
    execution_result_json: dict[str, Any]
    expires_at: datetime
    created_at: datetime


class WorkflowEvent(BaseModel):
    """Patient-facing step of what the assistant actually did. No raw payloads or internals."""

    type: Literal[
        "intent_identified",
        "tool_execution_completed",
        "tool_execution_failed",
        "confirmation_required",
        "booking_confirmed",
        "action_completed",
        "human_escalation_required",
        "agent_error",
    ]
    label: str
    status: Literal["done", "waiting", "failed"]


_INTENT_LABELS = {
    "book_appointment": "book an appointment",
    "search_doctors": "find a doctor",
    "check_availability": "check doctor availability",
    "check_appointment": "check your appointments",
    "check_journey_status": "check your journey status",
    "check_registration_status": "check your registration",
    "check_queue_status": "check your queue position",
    "discharge_instructions": "explain your discharge instructions",
    "check_follow_up": "check your follow-up",
    "hospital_faq": "answer a hospital question",
    "medical_concern": "respond to a health concern",
    "register_patient": "register you at the hospital",
    "submit_registration": "register you at the hospital",
    "request_consultation": "set up a consult with a doctor",
    "symptom_triage": "find the right doctor for your symptoms",
    "capabilities": "explain what I can do",
    "message_care_team": "send a message to your care team",
    "read_care_messages": "read your care team messages",
    "reply_care_message": "reply to your care team",
    "check_lab_results": "read your released test results",
    "check_prescriptions": "check your prescriptions",
    "request_refill": "request a prescription refill",
    "check_bills": "check your bills",
    "billing_query": "ask billing about a charge",
    "find_doctor": "find a doctor",
    "update_profile": "update your profile",
}
_DOCTOR_NOUNS = {
    "cardiology": "cardiologist",
    "dermatology": "dermatologist",
    "neurology": "neurologist",
    "pediatrics": "pediatrician",
    "orthopedics": "orthopedic doctor",
    "general medicine": "general physician",
}
_READ_TOOL_LABELS = {
    "get_patient_appointments": "Checked your appointments",
    "get_patient_journey": "Checked your journey status",
    "get_registration_status": "Checked your registration status",
    "get_queue_position": "Checked your queue position",
    "get_followup_schedule": "Checked your follow-ups",
    "get_patient_notifications": "Checked your notifications",
    "search_hospital_faq": "Searched hospital information",
    "retrieve_approved_discharge_instructions": "Looked up your discharge instructions",
}
_CARE_READ_LABELS = {
    "get_released_lab_results": "Checked your released test results",
    "get_my_prescriptions": "Checked your prescriptions",
    "get_my_invoices": "Checked your bills",
    "get_unread_care_messages": "Checked messages from your care team",
    "list_my_care_tasks": "Checked your care requests",
    "get_hospital_knowledge": "Looked up hospital information",
}
_ACTION_TOOL_LABELS = {
    "cancel_appointment": "Appointment cancelled",
    "reschedule_appointment": "Appointment rescheduled",
    "submit_registration": "Registration submitted",
    "check_in_patient": "Checked in for your visit",
    "update_patient_profile": "Profile updated",
}


def _plural(n: int, singular: str) -> str:
    return f"{n} {singular}" + ("s" if n != 1 else "")


def _tool_event(entry: dict[str, Any]) -> list[WorkflowEvent]:
    tool = str(entry.get("tool") or "")
    ok = bool(entry.get("success", True))
    data = entry.get("result") or {}

    def done(label: str, type_: str = "tool_execution_completed") -> list[WorkflowEvent]:
        return [WorkflowEvent(type=type_, label=label, status="done")]  # type: ignore[arg-type]

    if tool == "confirm_appointment_booking":
        if not ok:
            conflict = entry.get("error_type") == "ConflictError"
            label = "Slot no longer available" if conflict else "Could not complete the booking"
            return [WorkflowEvent(type="tool_execution_failed", label=label, status="failed")]
        appt = data.get("appointment") or {}
        ref = str(appt.get("appointment_id") or "")[:8]
        verb = "already booked" if data.get("already_confirmed") else "booked"
        events = []
        if not data.get("already_confirmed"):
            events += done("Slot re-checked")
        events += done(f"Appointment {verb} \u2014 ID {ref}", "booking_confirmed")
        return events
    if tool == "create_care_task":
        kind, queue = data.get("kind"), data.get("queue")
        who = data.get("doctor_name")
        short = f"Dr. {who.split()[-1]}" if who else None
        if not ok:
            return [
                WorkflowEvent(
                    type="tool_execution_failed",
                    label="Could not send your request",
                    status="failed",
                )
            ]
        if kind == "consult":
            return done(f"Consult request sent to {short or 'the doctor'}", "action_completed")
        target = short or str(queue or "care team").replace("_", " ")
        return done(f"Message sent to {target}", "action_completed")
    if tool == "reply_care_task":
        label = "Reply sent to your care team"
        if not ok:
            return [WorkflowEvent(type="tool_execution_failed", label=label, status="failed")]
        return done(label, "action_completed")
    if tool == "request_prescription_refill":
        if not ok:
            return [
                WorkflowEvent(
                    type="tool_execution_failed", label="Refill request failed", status="failed"
                )
            ]
        return done("Refill request sent to the pharmacy", "action_completed")
    if tool in _ACTION_TOOL_LABELS:
        if not ok:
            return [
                WorkflowEvent(
                    type="tool_execution_failed",
                    label=f"Could not complete: {_ACTION_TOOL_LABELS[tool].lower()}",
                    status="failed",
                )
            ]
        return done(_ACTION_TOOL_LABELS[tool], "action_completed")
    if not ok:
        return [
            WorkflowEvent(
                type="tool_execution_failed",
                label="Could not complete a lookup",
                status="failed",
            )
        ]
    if tool == "match_symptoms_to_doctors":
        docs = data.get("doctors") or []
        if not docs:
            return done("No specialty matched your symptoms")
        terms = (docs[0].get("matched_terms") or [None])[0]
        dept = docs[0].get("department_name") or "the right department"
        return done(f"Matched {terms} to {dept}" if terms else f"Matched your symptoms to {dept}")
    if tool == "lookup_doctor_profile":
        n = int(data.get("count") or 0)
        return done(f"Found {_plural(n, 'matching doctor')}" if n else "No matching doctors found")
    if tool == "get_released_lab_results":
        n = int(data.get("count") or 0)
        return done("Released results found" if n else "No released results yet")
    if tool == "get_unread_care_messages":
        n = int(data.get("count") or 0)
        return done(f"Found {_plural(n, 'new message')}" if n else "No new messages")
    if tool == "mark_care_messages_read":
        return done(f"Read {_plural(int(data.get('marked') or 0), 'new message')}")
    if tool == "get_my_invoices":
        n = int(data.get("count") or 0)
        return done(f"Found {_plural(n, 'bill')}" if n else "No bills on record")
    if tool == "get_my_prescriptions":
        n = int(data.get("count") or 0)
        return done(f"Found {_plural(n, 'prescription')}" if n else "No prescriptions on record")
    if tool in {"search_hospital_faq", "search_hospital_policies"} and "citations" in data:
        count = len(data["citations"])
        return done(
            f"Found {_plural(count, 'hospital source')}"
            if count
            else "No matching hospital source found"
        )
    if tool in _CARE_READ_LABELS:
        return done(_CARE_READ_LABELS[tool])
    if tool == "search_doctors":
        doctors = data.get("doctors") or []
        if not doctors:
            return done("No matching doctors found")
        specs = {str(d.get("specialisation") or "").lower() for d in doctors}
        noun = _DOCTOR_NOUNS.get(next(iter(specs)), "doctor") if len(specs) == 1 else "doctor"
        return done(f"Found {_plural(len(doctors), noun)}")
    if tool == "check_available_slots":
        count = int(data.get("count") or len(data.get("slots") or []))
        try:
            day = date.fromisoformat(str(data.get("target_date")))
            when = f" on {day:%a} {day.day} {day:%b}"
        except ValueError:
            when = ""
        return done(f"Found {_plural(count, 'open slot')}{when}")
    if tool == "create_pending_booking":
        return done("Checked the slot is open" if data.get("slot_available") else "Slot not open")
    if tool in _READ_TOOL_LABELS:
        return done(_READ_TOOL_LABELS[tool])
    return []


_PROPOSAL_LABELS = {
    "pending": ("Waiting for your confirmation", "waiting"),
    "executed": ("You confirmed", "done"),
    "rejected": ("You declined", "done"),
    "expired": ("Confirmation expired", "failed"),
    "failed": ("Confirmation could not be completed", "failed"),
}


def build_workflow_events(
    *,
    sender: str,
    intent: str | None,
    tool_results: list[dict[str, Any]],
    proposal_status: str | None,
    safety_flagged: bool,
) -> list[WorkflowEvent]:
    """Derive patient-friendly workflow steps from persisted turn data only."""
    if sender != "assistant":
        return []
    events: list[WorkflowEvent] = []
    if intent in _INTENT_LABELS:
        events.append(
            WorkflowEvent(
                type="intent_identified",
                label=f"Understood: {_INTENT_LABELS[intent]}",
                status="done",
            )
        )
    if safety_flagged:
        events.append(
            WorkflowEvent(
                type="human_escalation_required",
                label="Gave the emergency and doctor route",
                status="done",
            )
        )
    for entry in tool_results or []:
        events.extend(_tool_event(entry))
    if proposal_status in _PROPOSAL_LABELS:
        label, status = _PROPOSAL_LABELS[proposal_status]
        events.append(
            WorkflowEvent(
                type="confirmation_required",
                label=label,
                status=status,  # type: ignore[arg-type]
            )
        )
    return events


class OfferedSlot(BaseModel):
    """A slot the assistant actually offered this turn; label is in hospital time."""

    doctor_id: UUID
    doctor_name: str
    scheduled_at: datetime
    label: str


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    sender: MessageSender
    content: str
    detected_language: str
    intent: str | None
    extracted_entities_json: dict[str, Any]
    tool_results_json: list[dict[str, Any]]
    safety_flagged: bool
    created_at: datetime
    action_proposal: ActionProposalRead | None = None
    citations: list[SourceCitation] = Field(default_factory=list)
    workflow_events: list[WorkflowEvent] = Field(default_factory=list)
    offered_slots: list[OfferedSlot] = Field(default_factory=list)

    @model_validator(mode="after")
    def populate_offered_slots(self) -> "ChatMessageRead":
        if not self.offered_slots and self.sender == MessageSender.ASSISTANT:
            raw = (self.extracted_entities_json or {}).get("offered_slots") or []
            self.offered_slots = [OfferedSlot.model_validate(x) for x in raw]
        return self

    @model_validator(mode="after")
    def populate_workflow_events(self) -> "ChatMessageRead":
        if not self.workflow_events:
            self.workflow_events = build_workflow_events(
                sender=self.sender.value,
                intent=self.intent,
                tool_results=self.tool_results_json,
                proposal_status=self.action_proposal.status.value if self.action_proposal else None,
                safety_flagged=self.safety_flagged,
            )
        return self

    @model_validator(mode="after")
    def populate_citations_from_tools(self) -> "ChatMessageRead":
        if not self.citations and self.tool_results_json:
            extracted: list[SourceCitation] = []
            for entry in self.tool_results_json:
                if entry.get("tool") in {
                    "retrieve_hospital_knowledge",
                    "search_hospital_faq",
                    "search_hospital_policies",
                }:
                    raw_citations = (entry.get("result") or {}).get("citations") or []
                    for item in raw_citations:
                        extracted.append(SourceCitation.model_validate(item))
            self.citations = list({(c.document_id, c.chunk_index): c for c in extracted}.values())
        return self


class ChatTurnResponse(BaseModel):
    conversation: ConversationRead
    user_message: ChatMessageRead
    assistant_message: ChatMessageRead
    activity_status: list[str] = Field(default_factory=list)


class AgentStateSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    conversation_id: UUID
    patient_id: UUID
    journey_id: UUID | None = None
    current_journey_stage: str | None = None
    current_intent: str | None = None
    current_task: str | None = None
    extracted_entities_json: dict[str, Any] = Field(default_factory=dict)
    pending_action_json: dict[str, Any] | None = None
    pending_proposal_id: UUID | None = None
    approval_status: str
    executed_tools_json: list[dict[str, Any]] = Field(default_factory=list)
    tool_results_json: list[dict[str, Any]] = Field(default_factory=list)
    last_successful_operation: str | None = None
    remaining_subtasks_json: list[str] = Field(default_factory=list)
    conversation_language: str
    last_checkpoint_id: str | None = None
    updated_at: datetime


class VoiceConsentRead(BaseModel):
    notice_id: str
    notice: str
    granted: bool


class VoiceConsentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notice_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    granted: StrictBool


class RealtimeSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID


class RealtimeSessionResponse(BaseModel):
    client_secret: str
    expires_at: int
    webrtc_url: str
    model: str


class VoiceTranscribeRequest(BaseModel):
    audio_base64: str = Field(min_length=4, max_length=8_000_000)
    mime_type: str = Field(default="audio/webm", max_length=64)
    filename: str = Field(default="recording.webm", max_length=120)
    language: str | None = Field(default=None, min_length=2, max_length=10)


class VoiceTurnRequest(VoiceTranscribeRequest):
    synthesize_audio: bool = True


class VoiceTranscribeResponse(BaseModel):
    transcript: str
    detected_language: str
    confidence: float
    needs_clarification: bool
    provider_name: str


class VoiceSynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str = Field(default="en", min_length=2, max_length=10)
    voice: str | None = Field(default=None, max_length=32)


class VoiceSynthesizeResponse(BaseModel):
    audio_base64: str
    content_type: str
    language: str
    provider_name: str
    duration_estimate_ms: int | None = None


class VoiceTurnResponse(BaseModel):
    transcription: VoiceTranscribeResponse
    voice_clarification_required: bool = False
    clarification_message: str | None = None
    turn: ChatTurnResponse | None = None
    assistant_audio: VoiceSynthesizeResponse | None = None
