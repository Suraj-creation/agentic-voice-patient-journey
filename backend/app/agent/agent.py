from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent import care_flows
from app.agent.approval import ApprovalManager
from app.agent.graph import compile_patient_agent_graph
from app.agent.intent import AgentIntent, legacy_assistant_intent
from app.agent.memory import AgentMemoryStore, SQLAlchemyCheckpointSaver
from app.agent.state import create_initial_agent_state
from app.agent.tool_registry import ToolExecutionContext
from app.agent.tools import get_default_tool_registry
from app.core.config import get_settings
from app.core.hospital_time import format_hospital
from app.modules.ai_assistant.intent import AssistantIntent
from app.modules.ai_assistant.models import (
    AIConversation,
    AIMessage,
    MessageSender,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.ai_assistant.providers.base import LLMMessage, LLMProvider
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User
from app.modules.care.service import CareService
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor
from app.modules.rag.embeddings.base import EmbeddingProvider

_CARRY_ENTITY_KEYS = (
    "answer_sections",
    "partial_answer",
    "doctor_name",
    "department_or_specialisation",
    "preferred_date",
    "preferred_time",
    "_doctor_id",
    "_doctor_name",
    "_department_id",
)


class AgentTurnOutput(BaseModel):
    """Structured result of running one turn through the LangGraph Patient Journey Agent."""

    reply_text: str
    stored_intent: str = AgentIntent.GENERAL_GUIDANCE.value
    assistant_intent: AssistantIntent
    agent_intent: AgentIntent
    extracted_entities: dict[str, Any] = Field(default_factory=dict)
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    activity_status: list[str] = Field(default_factory=list)
    safety_flagged: bool = False
    skip_translation: bool = False
    proposal_draft: dict[str, Any] | None = None
    approval_status: str = "none"
    offered_slots: list[dict[str, Any]] = Field(default_factory=list)


_ANNOUNCED_CAP = 50
_LEGACY_STORED = frozenset(
    i for i in AgentIntent if legacy_assistant_intent(i) != AssistantIntent.GENERAL_GUIDANCE
) | {AgentIntent.GENERAL_GUIDANCE}


def _relay_line(new: list[Any]) -> str:
    """One short spoken line announcing unread care-team messages."""
    last = new[-1]
    who = last.author_name or last.author_role.replace("_", " ")
    if len(new) == 1:
        return f'You have a new message from {who} about "{last.task_subject}". Want me to read it?'
    return (
        f"You have {len(new)} new messages from your care team, the latest from {who}. "
        "Want me to read them?"
    )


# Greetings and "what can you do" end with an open question that "yes" does not answer.
_CHATTY_INTENTS = frozenset({AgentIntent.SMALL_TALK, AgentIntent.CAPABILITIES})
_DROPPED_LABEL = {
    "consult": "the consult request",
    "message": "your message",
    "reply": "your reply",
    "refill": "the refill request",
    "register": "the registration",
}


def _relay_note(new: list[Any]) -> str:
    """The same news as a side note, for replies that already end with their own question."""
    last = new[-1]
    who = last.author_name or last.author_role.replace("_", " ")
    what = "a new message" if len(new) == 1 else f"{len(new)} new messages"
    return f'(Also, you have {what} from {who}. Just say "read my messages" when you are ready.)'


def _recover_prior_booking_entities(prior_messages: list[AIMessage]) -> dict[str, Any]:
    """Recover carried-over booking entities from incomplete recent turns (Scenario C)."""
    if not prior_messages:
        return {}

    last_assistant = next(
        (m for m in reversed(prior_messages) if m.sender == MessageSender.ASSISTANT),
        None,
    )
    if last_assistant is None:
        return {}
    if last_assistant.intent != AssistantIntent.BOOK_APPOINTMENT.value:
        return {}
    if last_assistant.action_proposal and last_assistant.action_proposal.status in {
        ProposalStatus.EXECUTED,
        ProposalStatus.REJECTED,
    }:
        return {}

    recovered: dict[str, Any] = {"_prior_booking_active": True}
    for msg in reversed(prior_messages[-6:]):
        if msg.intent and msg.intent != AssistantIntent.BOOK_APPOINTMENT.value:
            break
        raw_entities = msg.extracted_entities_json or {}
        for key in _CARRY_ENTITY_KEYS:
            if key not in recovered and raw_entities.get(key):
                recovered[key] = raw_entities[key]
        if "_doctor_id" not in recovered and msg.tool_results_json:
            for tr in msg.tool_results_json:
                if tr.get("tool") == "search_doctors":
                    docs = ((tr.get("result") or {}).get("doctors")) or []
                    if len(docs) == 1:
                        recovered["_doctor_id"] = docs[0]["doctor_id"]
                        recovered["_doctor_name"] = docs[0]["full_name"]
                        recovered["_department_id"] = docs[0]["department_id"]
                        break
    return recovered


def _proposal_display_fields(
    db: Session, payload: dict[str, Any], draft: dict[str, Any]
) -> dict[str, Any]:
    """doctor_name, scheduled_at (UTC ISO) and department so the UI need not parse text."""
    doctor_id = payload.get("doctor_id") or payload.get("new_doctor_id") or draft.get("doctor_id")
    if not doctor_id and payload.get("appointment_id"):
        appt = db.get(Appointment, UUID(str(payload["appointment_id"])))
        doctor_id = appt.doctor_id if appt is not None else None
    doctor = db.get(Doctor, UUID(str(doctor_id))) if doctor_id else None
    department = db.get(Department, doctor.department_id) if doctor is not None else None
    raw_when = payload.get("scheduled_at") or payload.get("new_scheduled_at")
    when = None
    if raw_when:
        dt = datetime.fromisoformat(str(raw_when).replace("Z", "+00:00"))
        when = (
            (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))
            .astimezone(timezone.utc)
            .isoformat()
        )
    return {
        "doctor_name": doctor.full_name if doctor is not None else draft.get("doctor_name"),
        "scheduled_at": when,
        "department": department.name if department is not None else None,
    }


def _hospital_text(iso: str) -> str:
    return format_hospital(datetime.fromisoformat(str(iso).replace("Z", "+00:00")))


def _clean_persisted_entities(entities: dict[str, Any], language: str) -> dict[str, Any]:
    """Keep public/resumable entity fields while stripping volatile graph control keys."""
    clean: dict[str, Any] = {"detected_language": language}
    for key in _CARRY_ENTITY_KEYS:
        if entities.get(key) is not None:
            clean[key] = entities[key]
    return clean


class PatientJourneyAgent:
    """High-level runtime facade executing the LangGraph Patient Journey Agent."""

    @staticmethod
    def run_turn(
        db: Session,
        *,
        actor: User,
        patient_id: UUID,
        conv: AIConversation,
        prior_messages: list[AIMessage],
        history: list[LLMMessage],
        user_input: str,
        normalized_english_input: str,
        target_language: str,
        context_summary: dict[str, Any],
        llm_provider: LLMProvider,
        embedding_provider: EmbeddingProvider | None = None,
        reference_now: datetime | None = None,
        speech_confidence: float | None = None,
    ) -> AgentTurnOutput:
        settings = get_settings()

        # Load non-expired pending action proposal cleanly via ApprovalManager.
        active_pending = ApprovalManager.get_active_pending(
            db, conversation_id=conv.id, actor=actor
        )
        pending_action_dict = (
            ApprovalManager.proposal_to_pending_dict(db, active_pending)
            if active_pending is not None
            else None
        )

        initial_state = create_initial_agent_state(
            user_id=actor.id,
            patient_id=patient_id,
            conversation_id=conv.id,
            journey_id=UUID(context_summary["journey_id"])
            if context_summary.get("journey_id")
            else conv.journey_id,
            current_journey_stage=context_summary.get("current_stage"),
            conversation_language=target_language,  # type: ignore[arg-type]
            user_input=user_input.strip(),
            normalized_english_input=normalized_english_input.strip(),
            max_steps=settings.AGENT_MAX_STEPS,
        )
        saved_exec_state = AgentMemoryStore.get_for_actor(db, conversation_id=conv.id, actor=actor)
        resumed_entities = (
            {}
            if pending_action_dict is not None
            else (
                AgentMemoryStore.extract_resumable_entities(saved_exec_state)
                or _recover_prior_booking_entities(prior_messages)
            )
        )
        if (
            saved_exec_state is not None
            and saved_exec_state.approval_status == "executed"
            and saved_exec_state.last_successful_operation == "confirm_appointment_booking"
        ):
            resumed_entities = {**resumed_entities, "_last_booking_executed": True}
        carried = AgentMemoryStore.extract_carried_entities(saved_exec_state)
        resumed_entities = {**carried, **resumed_entities}
        announced: list[str] = list(carried.get("_announced_msgs") or [])
        try:
            unread = CareService.unread_for_patient(db, actor=actor)
        except Exception:  # relay is best effort; never block the turn
            unread = []
        new_unread = [m for m in unread if str(m.message_id) not in announced]
        initial_state["extracted_entities"] = resumed_entities
        if pending_action_dict is not None and active_pending is not None:
            initial_state["pending_action"] = pending_action_dict
            initial_state["pending_proposal_id"] = str(active_pending.id)
            initial_state["approval_status"] = "awaiting_confirmation"

        ctx = ToolExecutionContext(
            db=db,
            actor=actor,
            conversation_id=conv.id,
            journey_id=UUID(initial_state["journey_id"])
            if initial_state.get("journey_id")
            else None,
            requested_language=target_language,
            embedding_provider=embedding_provider,
        )
        registry = get_default_tool_registry()
        checkpointer = SQLAlchemyCheckpointSaver(db, defer_db_flush=True)
        graph = compile_patient_agent_graph(checkpointer=checkpointer)
        thread_config = {
            "configurable": {
                "thread_id": str(conv.id),
                "ctx": ctx,
                "registry": registry,
                "llm_provider": llm_provider,
                "history": history,
                "context_summary": context_summary,
                "timezone_name": settings.AGENT_TIMEZONE,
                "reference_now": reference_now,
                "speech_confidence": speech_confidence,
            }
        }

        final_state = graph.invoke(initial_state, config=thread_config)
        checkpointer.flush_to_db()
        latest_ck = checkpointer.get_tuple({"configurable": {"thread_id": str(conv.id)}})
        last_checkpoint_id = (
            str(latest_ck.config["configurable"]["checkpoint_id"]) if latest_ck else None
        )

        final_entities = dict(final_state.get("extracted_entities") or {})
        final_approval = str(final_state.get("approval_status") or "none")
        reply_text = str(final_state.get("final_response") or "")
        agent_intent_now = AgentIntent(
            final_state.get("current_intent") or AgentIntent.GENERAL_GUIDANCE.value
        )
        if agent_intent_now == AgentIntent.READ_CARE_MESSAGES:
            announced = [*announced, *(str(m.message_id) for m in new_unread)]
        elif (
            new_unread
            and not final_state.get("safety_flagged")
            and final_approval not in {"awaiting_confirmation", "confirmed"}
            and active_pending is None
            and not final_entities.get("_flow")
            and reply_text
        ):
            open_question = (
                final_state.get("needs_clarification")
                or final_entities.get("_offered_slots")
                or reply_text.rstrip().endswith("?")
            )
            if open_question and agent_intent_now not in _CHATTY_INTENTS:
                # The reply already asks something: answering "yes" must answer that question,
                # so the new message is mentioned after it, with no competing offer.
                reply_text = f"{reply_text} {_relay_note(new_unread)}"
            else:
                reply_text = f"{_relay_line(new_unread)} {reply_text}"
                final_entities["_flow"] = care_flows.new_flow("read_offer", "offer", {})
            announced = [*announced, *(str(m.message_id) for m in new_unread)]
        dropped = final_entities.pop("_flow_dropped", None)
        if dropped and reply_text:
            what = _DROPPED_LABEL.get(str(dropped), "that earlier request")
            reply_text = f"I have kept {what} unsent for now. {reply_text}"
        final_entities["_announced_msgs"] = announced[-_ANNOUNCED_CAP:]
        tool_results: list[dict[str, Any]] = list(final_state.get("tool_results") or [])

        # Reconcile prior DB pending proposal status from LangGraph outcome.
        if active_pending is not None:
            if final_entities.get("_supersede_pending"):
                active_pending.status = ProposalStatus.EXPIRED
            elif final_approval == "executed":
                exec_res: dict[str, Any] = {}
                exec_tools = {
                    "confirm_appointment_booking",
                    "cancel_appointment",
                    "reschedule_appointment",
                    "submit_registration",
                    "check_in_patient",
                    "update_patient_profile",
                }
                for tr in reversed(tool_results):
                    if tr.get("tool") in exec_tools and tr.get("success"):
                        exec_res = tr.get("result") or {}
                        break
                active_pending.status = ProposalStatus.EXECUTED
                active_pending.execution_result_json = exec_res
            elif final_approval == "rejected":
                active_pending.status = ProposalStatus.REJECTED
            elif final_approval == "failed":
                active_pending.status = ProposalStatus.FAILED
                active_pending.execution_result_json = {
                    "error": final_state.get("last_error") or "Slot no longer available."
                }

        # Stage a new AIActionProposal whenever graph transitions to awaiting_confirmation.
        proposal_draft: dict[str, Any] | None = None
        is_new_pending = (
            final_approval == "awaiting_confirmation"
            and final_state.get("pending_action") is not None
            and (active_pending is None or bool(final_entities.get("_supersede_pending")))
        )
        if is_new_pending:
            draft = dict(final_state["pending_action"])
            action_enum = ProposalActionType(str(draft["action_type"]))
            raw_payload = dict(draft.get("payload") or {})
            if not raw_payload and action_enum == ProposalActionType.BOOK_APPOINTMENT:
                raw_payload = {
                    "doctor_id": str(draft["doctor_id"]),
                    "journey_id": initial_state.get("journey_id"),
                    "scheduled_at": draft["scheduled_at_utc"],
                    "duration_minutes": int(draft.get("duration_minutes", 30)),
                    "reason_for_visit": draft.get("reason_for_visit")
                    or "Scheduled via AI assistant",
                }
            validated_payload = ApprovalManager.validate_payload_for_action(
                action_enum, raw_payload
            )
            if action_enum in {
                ProposalActionType.BOOK_APPOINTMENT,
                ProposalActionType.RESCHEDULE_APPOINTMENT,
            }:
                # Display fields for the confirmation card (ignored by the executing tool).
                validated_payload.update(_proposal_display_fields(db, validated_payload, draft))
            doc_label = draft.get("doctor_name") or "Doctor"
            if action_enum == ProposalActionType.CANCEL_APPOINTMENT:
                summary_text = f"Cancel appointment {validated_payload['appointment_id']}"
            elif action_enum == ProposalActionType.RESCHEDULE_APPOINTMENT:
                summary_text = (
                    f"Reschedule appointment with {doc_label} to "
                    f"{_hospital_text(validated_payload['new_scheduled_at'])}"
                )
            elif action_enum == ProposalActionType.BOOK_APPOINTMENT:
                summary_text = (
                    f"Book appointment with {doc_label} at "
                    f"{_hospital_text(validated_payload['scheduled_at'])}"
                )
            elif action_enum == ProposalActionType.SUBMIT_REGISTRATION:
                summary_text = "Submit patient registration for staff verification"
            elif action_enum == ProposalActionType.CHECK_IN_VISIT:
                summary_text = "Check in for hospital visit"
            elif action_enum == ProposalActionType.UPDATE_PATIENT_PROFILE:
                summary_text = "Update patient profile preferences"
            else:
                summary_text = f"Execute {action_enum.value}"
            proposal_draft = {
                "action_type": action_enum,
                "summary": summary_text,
                "payload_json": validated_payload,
            }

        assistant_intent = AssistantIntent(
            final_entities.get("_assistant_intent") or AssistantIntent.GENERAL_GUIDANCE.value
        )
        agent_intent = agent_intent_now
        # Legacy intents keep their stored value; new care intents are stored as themselves.
        stored_intent = (
            assistant_intent.value if agent_intent in _LEGACY_STORED else agent_intent.value
        )
        if final_state.get("safety_flagged") and agent_intent == AgentIntent.SYMPTOM_TRIAGE:
            stored_intent = AssistantIntent.MEDICAL_CONCERN.value  # emergency routing
        skip_translation = bool(final_entities.get("_skip_translation", False))

        remaining_proposal_id: UUID | None = None
        if (
            final_approval == "awaiting_confirmation"
            and active_pending is not None
            and not is_new_pending
            and not final_entities.get("_supersede_pending")
        ):
            remaining_proposal_id = active_pending.id

        # A booking may have just created the patient's journey; bind it to this conversation
        # so history, journey stage and later turns all resolve the same journey.
        resolved_journey = final_state.get("journey_id") or initial_state.get("journey_id")
        if resolved_journey and conv.journey_id is None:
            conv.journey_id = UUID(str(resolved_journey))

        AgentMemoryStore.save_state(
            db,
            conversation_id=conv.id,
            user_id=actor.id,
            patient_id=patient_id,
            journey_id=UUID(str(resolved_journey)) if resolved_journey else None,
            current_journey_stage=final_state.get("current_journey_stage"),
            current_intent=agent_intent.value,
            current_task=final_state.get("current_task"),
            extracted_entities=final_entities,
            pending_action=final_state.get("pending_action"),
            pending_proposal_id=remaining_proposal_id,
            approval_status=final_approval,
            executed_tools=list(final_state.get("executed_tools") or []),
            tool_results=tool_results,
            last_successful_operation=final_state.get("last_successful_operation"),
            remaining_subtasks=list(final_state.get("remaining_subtasks") or []),
            conversation_language=target_language,
            last_checkpoint_id=last_checkpoint_id,
        )

        return AgentTurnOutput(
            reply_text=reply_text,
            stored_intent=stored_intent,
            assistant_intent=assistant_intent,
            agent_intent=agent_intent,
            extracted_entities=_clean_persisted_entities(final_entities, target_language),
            tool_results=tool_results,
            activity_status=list(final_state.get("activity_status") or []),
            safety_flagged=bool(final_state.get("safety_flagged", False)),
            skip_translation=skip_translation,
            proposal_draft=proposal_draft,
            approval_status=final_approval,
            offered_slots=(
                list(final_entities.get("_offered_now") or [])
                if final_entities.get("_offered_slots") and final_approval != "executed"
                else []
            ),
        )
