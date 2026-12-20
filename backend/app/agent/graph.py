import re
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agent import care_flows
from app.agent.entities import resolve_booking_entities
from app.agent.intent import (
    AgentIntent,
    detect_agent_intent,
    is_filler,
    is_social,
    legacy_assistant_intent,
    parse_agent_intent,
)
from app.agent.locations import (
    has_location_cue,
    is_navigation_request,
    location_reply,
    room_block_followup,
    stage_directions,
)
from app.agent.patient_requests import (
    FLEXIBLE_SLOT,
    OTHER_PATIENT_SLOT,
    authorizes_flexible_booking,
    requests_booking,
)
from app.agent.planner import AgentPlanner
from app.agent.policies import ToolPermissionPolicy
from app.agent.prompts import build_system_prompt
from app.agent.questions import Answers, Plan, Question, plan_questions
from app.agent.state import AgentState
from app.agent.tool_registry import AgentToolRegistry, ToolExecutionContext
from app.agent.tools.knowledge_tools import suggest_topics
from app.agent.triage import SYMPTOM_MENTION_RE as _SYMPTOM_MENTION_RE
from app.agent.triage import doctor_blurb, emergency_reply, has_red_flag, modes_phrase
from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.hospital_time import as_utc, to_hospital
from app.modules.ai_assistant.guardrails import (
    EMERGENCY_RESPONSES,
    get_insufficient_rag_message,
)
from app.modules.ai_assistant.intent import AssistantIntent
from app.modules.ai_assistant.providers.base import LLMMessage, LLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.auth.models import UserRole
from app.modules.doctors.models import Doctor
from app.modules.journeys.models import JourneyStatus
from app.modules.navigation.service import appointment_directions, destination
from app.modules.patients.service import PatientService
from app.modules.rag.lexical import section_hint

_FAQ_MARKERS = (
    "hours",
    "visiting",
    "insurance",
    "billing",
    "policy",
    "policies",
    "location",
    "floor",
    "where",
    "documents",
    "helipad",
    "recipe",
    "password",
)
_BOOKING_CUE_RE = re.compile(
    r"\b(book|booking|schedule|appointment|appointments|consult|consultation"
    r"|see (?:a|an|the|dr)|visit (?:a|an|the|dr))\b",
    re.IGNORECASE,
)


_MY_APPOINTMENT_RE = re.compile(r"\bmy\s+(?:\w+\s+)?appointments?\b", re.IGNORECASE)


def _cfg(config: RunnableConfig) -> dict[str, Any]:
    return config.get("configurable", {})


def _wall_clock(iso_str: str) -> datetime:
    """Slot/appointment instants are UTC; patients are always shown hospital local time."""
    return to_hospital(datetime.fromisoformat(iso_str))


def _local_date_iso(iso_str: str) -> str:
    return _wall_clock(iso_str).date().isoformat()


def _time_label(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def _format_slot_label(iso_str: str) -> str:
    """Short slot label, e.g. 'Mon 21 Dec, 2:00 PM'."""
    dt = _wall_clock(iso_str)
    return f"{dt:%a} {dt.day} {dt:%b}, {_time_label(dt)}"


def _format_when(iso_str: str) -> str:
    """Spoken-style date and time, e.g. 'Monday, 21 December at 2:00 PM'."""
    dt = _wall_clock(iso_str)
    return f"{dt:%A}, {dt.day} {dt:%B} at {_time_label(dt)}"


def slot_labels(slots: list[dict[str, Any]]) -> list[str]:
    """Labels read out to the patient (and shown on buttons): time only when all on one day."""
    shown = [_wall_clock(x["scheduled_at"]) for x in slots]
    one_day = len({d.date() for d in shown}) <= 1
    return [_time_label(d) if one_day else _format_slot_label(d.isoformat()) for d in shown]


_MAX_OFFERED_SLOTS = 6


def _format_slot_list(slots: list[dict[str, Any]], limit: int = _MAX_OFFERED_SLOTS) -> str:
    labels = ", ".join(slot_labels(slots[:limit]))
    extra = len(slots) - limit
    return f"{labels} (and {extra} more)" if extra > 0 else labels


def _appointments_reply(
    active: list[dict[str, Any]], ctx: ToolExecutionContext | None = None
) -> str:
    """Upcoming visits, soonest first, each with the doctor and the time."""
    active = sorted(active, key=lambda a: a["scheduled_at"])

    def one(a: dict[str, Any]) -> str:
        who = a.get("doctor_name") or "your doctor"
        tail = "" if a.get("status") == "confirmed" else f" ({a['status']})"
        location = appointment_directions(ctx.db, a.get("doctor_id")) if ctx else ""
        return f"{who} on {_format_when(a['scheduled_at'])}{tail}.{location}"

    if len(active) == 1:
        return (
            f"You have one upcoming appointment with {one(active[0])} Would you like to change it?"
        )
    lines = " ".join(one(a) for a in active[:4])
    more = f" There are {len(active) - 4} more under Appointments." if len(active) > 4 else ""
    return (
        f"You have {len(active)} upcoming appointments. {lines}{more} Would you like to change any?"
    )


def _offer_slots(entities: dict[str, Any], slots: list[dict[str, Any]]) -> None:
    """Record the slots read out this turn (limit matches _format_slot_list)."""
    shown = slots[:_MAX_OFFERED_SLOTS]
    entities["_offered_slots"] = [x["scheduled_at"] for x in shown]
    # Not in the persisted key set: only exists for the turn that offered them.
    entities["_offered_now"] = [
        {
            "doctor_id": str(x["doctor_id"]),
            "doctor_name": x["doctor_name"],
            "scheduled_at": as_utc(datetime.fromisoformat(x["scheduled_at"])).isoformat(),
            "label": label,
        }
        for x, label in zip(shown, slot_labels(shown), strict=True)
    ]


def _readback(pending: dict[str, Any]) -> str:
    """Doctor + date + time read-back used before any booking confirmation."""
    doctor = pending.get("doctor_name") or "your selected doctor"
    when = pending.get("scheduled_at_utc")
    return f"{doctor} on {_format_when(str(when))}" if when else str(doctor)


def _pending_reminder(pending: dict[str, Any]) -> str:
    """Re-ask for explicit confirmation without treating vague replies as consent."""
    if str(pending.get("action_type") or "BOOK_APPOINTMENT") != "BOOK_APPOINTMENT":
        return (
            "I have not done anything yet. Please say 'Yes, confirm' to go ahead with the "
            "pending request, or 'No, cancel' to decline."
        )
    return (
        "I have not booked anything yet. Your pending appointment is with "
        f"{_readback(pending)}. Please say 'Yes, book it' to confirm, or tell me a "
        "different date or time."
    )


def _already_booked_reply(ctx: ToolExecutionContext) -> str:
    appt = ctx.db.scalar(
        select(Appointment)
        .where(
            Appointment.patient_id == PatientService.get_for_user(ctx.db, user_id=ctx.actor.id).id,
            Appointment.status != AppointmentStatus.CANCELLED,
        )
        .order_by(Appointment.created_at.desc())
    )
    if appt is None:
        return "There is nothing waiting for confirmation. How can I help?"
    return (
        "That appointment is already booked, so there is nothing more to confirm: "
        f"{_booked_summary(ctx.db, appt.doctor_id, appt.scheduled_at.isoformat())}."
        f"{appointment_directions(ctx.db, appt.doctor_id)} You will find it under Appointments."
    )


def _booked_summary(db: Any, doctor_id: Any, scheduled_iso: str) -> str:
    doctor = db.get(Doctor, UUID(str(doctor_id)))
    name = doctor.full_name if doctor is not None else "your doctor"
    return f"{name} on {_format_when(scheduled_iso)}"


def _match_offered_doctor(
    offered: list[dict[str, Any]], text: str, ordinal: int | None
) -> dict[str, Any] | None:
    """Resolve 'the first one' / 'Vikram' against the doctors we just listed to the patient."""
    if ordinal is not None and 1 <= ordinal <= len(offered):
        return offered[ordinal - 1]
    low = text.lower()
    hits = []
    for doc in offered:
        tokens = [t for t in re.findall(r"[a-z]+", doc["full_name"].lower()) if len(t) >= 3]
        if any(t != "dr" and re.search(rf"\b{re.escape(t)}\b", low) for t in tokens):
            hits.append(doc)
    return hits[0] if len(hits) == 1 else None


def _match_preferred_slot(
    slots: list[dict[str, Any]],
    *,
    preferred_time: str | None,
    time_window: list[str] | tuple[str, str] | None,
    slot_index: int | None,
    timezone_name: str,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Match an exact requested hour or window against real open slots."""
    if not slots:
        return None, []

    # preferred_time / time_window are hospital local wall-clock ("HH:MM"); slots are UTC.
    tz = ZoneInfo(timezone_name)

    def _hhmm(slot: dict[str, Any]) -> str:
        return as_utc(datetime.fromisoformat(slot["scheduled_at"])).astimezone(tz).strftime("%H:%M")

    if preferred_time:
        for slot in slots:
            if _hhmm(slot) == preferred_time:
                return slot, []
        return None, slots

    if time_window and len(time_window) == 2:
        start_hhmm, end_hhmm = time_window[0], time_window[1]
        in_window = [s_ for s_ in slots if start_hhmm <= _hhmm(s_) < end_hhmm]
        if not in_window:
            return None, slots
        if slot_index and 1 <= slot_index <= len(in_window):
            return in_window[slot_index - 1], []
        if len(in_window) == 1:
            return in_window[0], []
        return None, in_window

    if slot_index and 1 <= slot_index <= len(slots):
        return slots[slot_index - 1], []
    return slots[0], []


def _did_booking_change(
    pending: dict[str, Any],
    *,
    doctor_name: str | None,
    department: str | None,
    preferred_date: str | None,
    preferred_time: str | None,
    slot_index: int | None,
    time_window: tuple[str, str] | list[str] | None = None,
) -> bool:
    """Detect whether the patient changed doctor, date, or time on an active draft.

    A bare ordinal ("the second one") is not a change: it has no list to refer to while a
    proposal is already pending, so it is treated as ambiguous and never books.
    """
    pending_doc = (pending.get("doctor_name") or "").lower()
    if (
        doctor_name
        and doctor_name.lower() not in pending_doc
        and pending_doc not in doctor_name.lower()
    ):
        return True
    if department:
        return True
    pending_dt_raw = pending.get("scheduled_at_utc")
    if isinstance(pending_dt_raw, str):
        pending_dt = _wall_clock(pending_dt_raw)
        if preferred_date and pending_dt.date().isoformat() != preferred_date:
            return True
        if preferred_time and pending_dt.strftime("%H:%M") != preferred_time:
            return True
        if (
            time_window
            and len(time_window) == 2
            and not time_window[0] <= pending_dt.strftime("%H:%M") < time_window[1]
        ):
            return True
    elif preferred_date or preferred_time:
        return True
    return False


_PEND_ACTION_TO_AGENT_INTENT: dict[str, AgentIntent] = {
    "BOOK_APPOINTMENT": AgentIntent.BOOK_APPOINTMENT,
    "RESCHEDULE_APPOINTMENT": AgentIntent.RESCHEDULE_APPOINTMENT,
    "CANCEL_APPOINTMENT": AgentIntent.CANCEL_APPOINTMENT,
    "SUBMIT_REGISTRATION": AgentIntent.SUBMIT_REGISTRATION,
    "CHECK_IN_VISIT": AgentIntent.CHECK_IN_VISIT,
    "UPDATE_PATIENT_PROFILE": AgentIntent.UPDATE_PROFILE,
}


def _extract_profile_update_fields(text: str) -> dict[str, str]:
    updates: dict[str, str] = {}
    phone_m = re.search(r"(\+?\d[\d\s\-]{7,15}\d)", text)
    if phone_m:
        updates["phone"] = phone_m.group(1).strip()
    lower = text.lower()
    lang_map = {
        "english": "en",
        "hindi": "hi",
        "kannada": "kn",
        "bengali": "bn",
    }
    for word, code in lang_map.items():
        if word in lower:
            updates["preferred_language"] = code
            break
    addr_m = re.search(r"(?:address(?:\s+to)?)\s+(.+)$", text, re.IGNORECASE)
    if addr_m:
        updates["address"] = addr_m.group(1).strip(" .")
    return updates


_BOOKING_CARRY_INTENTS = frozenset(
    {
        AgentIntent.GENERAL_GUIDANCE,
        AgentIntent.FIND_DOCTOR,
        AgentIntent.RETRIEVE_HOSPITAL_INFO,
        AgentIntent.BOOK_APPOINTMENT,
    }
)
# While a multi-step care flow is open only these deterministic intents may interrupt it.
_FLOW_INTERRUPTS = frozenset(
    {
        AgentIntent.CAPABILITIES,
        AgentIntent.CANCEL_APPOINTMENT,
        AgentIntent.RESCHEDULE_APPOINTMENT,
        AgentIntent.CHECK_IN_VISIT,
    }
)
# A short request ("can I talk to Dr. Mehta?", "what are my results?") interrupts an open step;
# a statement ("about my reports") stays an answer to the question being asked.
_INTENT_SWITCHES = frozenset(
    {
        AgentIntent.REQUEST_CONSULTATION,
        AgentIntent.REGISTER_PATIENT,
        AgentIntent.REQUEST_REFILL,
        AgentIntent.CHECK_BILLS,
        AgentIntent.CHECK_LAB_RESULTS,
        AgentIntent.CHECK_PRESCRIPTIONS,
        AgentIntent.READ_CARE_MESSAGES,
        AgentIntent.BOOK_APPOINTMENT,
        AgentIntent.MESSAGE_CARE_TEAM,
    }
)
_REQUEST_FORM_RE = re.compile(
    r"^(can i|could i|can you|could you|i want|i need|i would like|i'd like|please|what|what's|"
    r"do i|any|show|check|read|tell me|how much|did)\b|.*\?$",
    re.IGNORECASE,
)
# Steps that ask the patient to pick a recipient or a doctor.
_CHOICE_STEPS = frozenset({("message", "queue"), ("message", "doctor"), ("consult", "doctor")})
_CHOICE_BOOK_RE = re.compile(r"\b(book|booking|schedule|appointment)\b", re.IGNORECASE)
_CHOICE_HELP_RE = re.compile(
    r"\b(suggest|recommend|don'?t know|do not know|not sure|any doctor|which doctor|"
    r"general (doctor|physician)|physician|you (find|choose|pick|decide))\b",
    re.IGNORECASE,
)
_CHOICE_SWITCH_INTENTS = _INTENT_SWITCHES | {AgentIntent.SYMPTOM_TRIAGE, AgentIntent.FIND_DOCTOR}
_CONFIRM_ESCAPE_INTENTS = _CHOICE_SWITCH_INTENTS | {
    AgentIntent.RETRIEVE_HOSPITAL_INFO,
    AgentIntent.CAPABILITIES,
    AgentIntent.CANCEL_APPOINTMENT,
    AgentIntent.RESCHEDULE_APPOINTMENT,
}


def _choice_step_switch(
    flow: dict[str, Any],
    flow_intent: AgentIntent,
    turn_intent: AgentIntent,
    text: str,
    doctor_name: str | None,
    department: str | None,
) -> AgentIntent | None:
    """Leave a 'pick one' step when the patient asks for something else or needs help choosing.

    Never asks the same question a third time: after two unanswered prompts the flow is dropped
    and the turn is routed on its own.
    """
    if doctor_name or department or care_flows.names_recipient(text):
        return None  # a named doctor, department or recipient answers the question asked
    if _CHOICE_BOOK_RE.search(text):
        return AgentIntent.BOOK_APPOINTMENT
    if _SYMPTOM_MENTION_RE.search(text):
        return AgentIntent.SYMPTOM_TRIAGE
    if _CHOICE_HELP_RE.search(text):
        return AgentIntent.FIND_DOCTOR
    if turn_intent in _CHOICE_SWITCH_INTENTS and turn_intent != flow_intent:
        return turn_intent
    if int(flow["data"].get("_stalls", 0)) >= 2:
        return turn_intent if turn_intent != flow_intent else AgentIntent.GENERAL_GUIDANCE
    return None


_PENDING_AMBIGUOUS_INTENTS = frozenset(
    {
        AgentIntent.GENERAL_GUIDANCE,
        AgentIntent.SMALL_TALK,
        AgentIntent.BOOK_APPOINTMENT,
        AgentIntent.RETRIEVE_HOSPITAL_INFO,
    }
)
_ENTITY_PASSTHROUGH = (
    "person_name",
    "symptom_text",
    "consult_mode",
    "queue",
    "message_body",
)


def _classify(
    cfg: dict[str, Any], english_text: str, flow_label: str | None
) -> tuple[AgentIntent, dict[str, Any]]:
    """Deterministic intent, upgraded by the LLM classifier (which returns AgentIntent values)."""
    llm_provider: LLMProvider | None = cfg.get("llm_provider")
    context_summary: dict[str, Any] = cfg.get("context_summary", {})
    det = detect_agent_intent(english_text)
    intent, extra = det, {}
    if llm_provider is not None and not isinstance(llm_provider, MockLLMProvider):
        try:
            result = llm_provider.classify_turn(
                system_prompt=build_system_prompt(context_summary, active_flow=flow_label),
                history=cfg.get("history", []),
                user_message=english_text,
                context_summary=context_summary,
                active_flow=flow_label,
            )
        except ExternalServiceError:
            result = None
        parsed = parse_agent_intent(result.intent) if result else None
        if parsed is not None and result is not None:
            intent, extra = parsed, dict(result.entities)
    # An explicit diagnosis / medicine ask can never be talked away by the classifier.
    if det == AgentIntent.MEDICAL_CONCERN:
        intent = AgentIntent.MEDICAL_CONCERN
    elif section_hint(english_text) and intent in {
        AgentIntent.GENERAL_GUIDANCE,
        AgentIntent.CHECK_BILLS,
        AgentIntent.CHECK_LAB_RESULTS,
        AgentIntent.CHECK_PRESCRIPTIONS,
    }:
        intent = AgentIntent.RETRIEVE_HOSPITAL_INFO
    if intent == AgentIntent.SUBMIT_REGISTRATION:
        intent = AgentIntent.REGISTER_PATIENT
    if intent in {AgentIntent.FIND_DOCTOR, AgentIntent.GENERAL_GUIDANCE} and has_location_cue(
        english_text
    ):
        intent = AgentIntent.RETRIEVE_HOSPITAL_INFO  # where is X: answered from the directory
    return intent, extra


def understand_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Classify patient intent, resolve Asia/Kolkata entities, and evaluate pending state."""
    cfg = _cfg(config)
    timezone_name: str = cfg.get("timezone_name", "Asia/Kolkata")
    reference_now: datetime | None = cfg.get("reference_now")
    speech_confidence: float | None = cfg.get("speech_confidence")

    raw_text = state["user_input"]
    english_text = state["normalized_english_input"]
    lang = state["conversation_language"]

    entities: dict[str, Any] = dict(state.get("extracted_entities") or {})
    flow = care_flows.live_flow(entities.pop("_flow", None))

    # Emergency red flags are answered first, before any routine workflow.
    if has_red_flag(english_text) or has_red_flag(raw_text):
        reply = (
            emergency_reply(english_text)
            if lang == "en"
            else EMERGENCY_RESPONSES.get(lang, emergency_reply(english_text))
        )
        entities["_assistant_intent"] = AssistantIntent.MEDICAL_CONCERN.value
        return {
            "current_intent": AgentIntent.SYMPTOM_TRIAGE.value,
            "current_task": "Emergency routing",
            "safety_flagged": True,
            "final_response": reply,
            "extracted_entities": entities,
        }

    ctx: ToolExecutionContext | None = cfg.get("ctx")
    if OTHER_PATIENT_SLOT.search(english_text):
        entities["_skip_llm_rewrite"] = True
        if flow:
            entities["_flow"] = flow
        if entities.get("_prior_booking_active"):
            entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value
        return {
            "current_intent": (
                AgentIntent.BOOK_APPOINTMENT.value
                if entities.get("_prior_booking_active")
                else AgentIntent.GENERAL_GUIDANCE.value
            ),
            "extracted_entities": entities,
            "final_response": (
                "I can check which times are open for you. Other patients' bookings are private."
            ),
        }

    flexible = bool(FLEXIBLE_SLOT.search(english_text))
    booking_requested = requests_booking(english_text)
    auto_book = bool(
        ctx
        and ctx.actor.role == UserRole.PATIENT
        and ctx.actor.email.lower() == get_settings().DEMO_PATIENT_EMAIL.lower()
        and (speech_confidence is None or speech_confidence >= 0.6)
        and authorizes_flexible_booking(english_text)
    )
    pure_booking_followup = bool(
        entities.get("_prior_booking_active")
        and (
            flexible
            or re.match(
                r"^\s*(?:(?:okay|ok|great|yes|sure)[,.\s]+)*(?:tomorrow|today|"
                r"next\s+\w+day|\d{1,2}\s*(?:a\.?m|p\.?m)|\d{4}-\d{2}-\d{2})\b",
                english_text,
                re.I,
            )
        )
    )
    if ctx and (not flow or flow["type"] not in care_flows.MULTI_STEP_FLOWS):
        remaining = entities.pop("_remaining_reads", [])
        previous_doctor = entities.pop("_read_doctor", None)
        previous_service = entities.pop("_read_service", None)
        resume = bool(
            remaining
            and re.fullmatch(
                r"(?:please )?(?:continue|go on|show (?:me )?the rest)[.! ]*", english_text, re.I
            )
        )
        if resume:
            plan = Plan([Question(**item) for item in remaining])
        elif not (auto_book or pure_booking_followup):
            plan = plan_questions(english_text)
        else:
            plan = None
        if (
            plan
            and state.get("pending_action")
            and len(plan.questions) == 1
            and plan.questions[0].kind == "slots"
            and not plan.booking
        ):
            plan = None
        if plan:
            if plan.booking and state.get("pending_action"):
                plan.questions.append(Question("action", plan.booking))
                plan.booking = None
            fc = care_flows.FlowContext(
                registry=cfg["registry"],
                ctx=ctx,
                text=english_text,
                timezone_name=timezone_name,
                reference_now=reference_now,
                speech_confidence=speech_confidence,
            )
            answers = Answers(fc, state.get("current_journey_stage"), state["max_steps"])
            if resume:
                answers.service = previous_service
                if previous_doctor:
                    answers.doctors = [previous_doctor]
            reply = answers.run(plan)
            if answers.remaining:
                entities["_remaining_reads"] = [vars(q) for q in answers.remaining]
                entities["_read_service"] = answers.service
                if len(answers.doctors) == 1:
                    entities["_read_doctor"] = answers.doctors[0]
            entities.update(
                _assistant_intent=AssistantIntent.GENERAL_GUIDANCE.value,
                _skip_llm_rewrite=True,
                _skip_translation=answers.protected,
                answer_sections=len(answers.sections),
                partial_answer=answers.partial,
            )
            update = {
                "current_intent": AgentIntent.GENERAL_GUIDANCE.value,
                "current_task": "Answer hospital questions",
                "extracted_entities": entities,
                "tool_results": fc.records,
                "executed_tools": [{"tool_name": r["tool"], "arguments": {}} for r in fc.records],
                "step_count": len(fc.records),
                "activity_status": fc.activities,
                "final_response": reply,
                "remaining_subtasks": [q.kind for q in answers.remaining],
                "last_successful_operation": next(
                    (r["tool"] for r in reversed(fc.records) if r["success"]), None
                ),
            }
            if answers.offered and not (
                plan.booking or answers.remaining or state.get("pending_action")
            ):
                selected = answers.offered[0]
                for key in ("preferred_time", "time_window", "doctor_name", "_offered_doctors"):
                    entities.pop(key, None)
                _offer_slots(entities, answers.offered)
                entities["_doctor_id"] = selected["doctor_id"]
                entities["_doctor_name"] = selected["doctor_name"]
                entities["preferred_date"] = _local_date_iso(selected["scheduled_at"])
                entities["_assistant_intent"] = AssistantIntent.CHECK_AVAILABILITY.value
                update["current_intent"] = AgentIntent.BOOK_APPOINTMENT.value
            if plan.booking:
                if len(fc.records) + 3 > state["max_steps"] or answers.protected or answers.partial:
                    entities["partial_answer"] = True
                    update["final_response"] += "\n\nPlease ask separately to start the booking."
                else:
                    # The ordinary booking planner alone can stage the proposal. A compound
                    # request never serves as confirmation for a previous proposal.
                    booking = resolve_booking_entities(
                        plan.booking, timezone_name=timezone_name, reference_now=reference_now
                    )
                    # An earlier availability lookup is read-only. Resolve this new booking
                    # request afresh so an old offer cannot choose the doctor or slot.
                    for key in (
                        "_doctor_id",
                        "_doctor_name",
                        "_department_id",
                        "_offered_slots",
                        "_offered_doctors",
                        "_searched_doctors",
                        "_available_slots",
                        "_prior_booking_active",
                    ):
                        entities.pop(key, None)
                    entities.update(
                        _assistant_intent=AssistantIntent.BOOK_APPOINTMENT.value,
                        _read_summary=reply,
                        doctor_name=booking.doctor_name,
                        department_or_specialisation=booking.department_or_specialisation,
                        preferred_date=booking.preferred_date.isoformat()
                        if booking.preferred_date
                        else None,
                        preferred_time=booking.preferred_time,
                        time_window=booking.time_window,
                    )
                    if (
                        not booking.doctor_name
                        and not booking.department_or_specialisation
                        and len(answers.doctors) == 1
                    ):
                        entities["doctor_name"] = answers.doctors[0]["full_name"]
                    update.update(
                        current_intent=AgentIntent.BOOK_APPOINTMENT.value, final_response=None
                    )
            return update
    previous = next(
        (m.content for m in reversed(cfg.get("history", [])) if m.role in {"patient", "user"}), ""
    )
    navigation_query = room_block_followup(english_text, previous)
    if ctx is not None and is_navigation_request(navigation_query):
        patient_id = UUID(state["patient_id"]) if state.get("patient_id") else None
        located = location_reply(
            ctx.db,
            navigation_query,
            patient_id=patient_id,
            stage=state.get("current_journey_stage"),
        )
        if located:
            entities["_navigation_reply"] = located
            entities["_assistant_intent"] = AssistantIntent.HOSPITAL_FAQ.value
            if flow is not None:
                entities["_flow"] = flow
            return {
                "current_intent": AgentIntent.RETRIEVE_HOSPITAL_INFO.value,
                "current_task": "Hospital directions",
                "normalized_english_input": navigation_query,
                "extracted_entities": entities,
            }

    resolved_en = resolve_booking_entities(
        english_text, timezone_name=timezone_name, reference_now=reference_now
    )
    resolved_raw = resolve_booking_entities(
        raw_text, timezone_name=timezone_name, reference_now=reference_now
    )
    doctor_name = resolved_en.doctor_name or resolved_raw.doctor_name
    department = (
        resolved_en.department_or_specialisation or resolved_raw.department_or_specialisation
    )
    pref_date = resolved_en.preferred_date or resolved_raw.preferred_date
    pref_time = resolved_en.preferred_time or resolved_raw.preferred_time
    time_window = resolved_en.time_window or resolved_raw.time_window
    slot_index = resolved_en.slot_index or resolved_raw.slot_index

    for stale in ("_filler", "_declined", *_ENTITY_PASSTHROUGH):
        entities.pop(stale, None)

    flow_label = flow["type"] if flow else None
    # A "pick one" step (who to message, which doctor) is where patients change their mind or
    # need help choosing, so it still gets the model's read of the turn.
    choice_step = flow is not None and (flow["type"], flow["step"]) in _CHOICE_STEPS
    agent_intent, llm_entities = _classify(
        # Free-text and confirm steps force the flow intent: skip the extra model round-trip.
        {**cfg, "llm_provider": None}
        if auto_book or (
            flow is not None and flow["type"] in care_flows.MULTI_STEP_FLOWS and not choice_step
        )
        else cfg,
        english_text,
        flow_label,
    )
    det_intent = detect_agent_intent(english_text)
    if det_intent == AgentIntent.SYMPTOM_TRIAGE and agent_intent in {
        AgentIntent.GENERAL_GUIDANCE,
        AgentIntent.RETRIEVE_HOSPITAL_INFO,
    }:
        agent_intent = det_intent
    if (
        det_intent != AgentIntent.MEDICAL_CONCERN
        and not (flow and flow["type"] in care_flows.MULTI_STEP_FLOWS)
        and (booking_requested or pure_booking_followup)
    ):
        agent_intent = AgentIntent.BOOK_APPOINTMENT
        if auto_book:
            entities["_auto_book_open_slot"] = True
        if flexible:
            entities["_booking_flexible"] = True
            # The current instruction delegates timing. Keep an explicitly supplied date
            # and discard time/offer constraints carried over from an earlier turn.
            for key in ("preferred_time", "time_window", "_offered_slots", "_offered_now"):
                entities.pop(key, None)
            if pref_date is None:
                entities.pop("preferred_date", None)
                entities.pop("_available_slots", None)
        if _SYMPTOM_MENTION_RE.search(english_text):
            entities["symptom_text"] = english_text[:400]
        if pure_booking_followup and not resolved_en.doctor_name and not resolved_raw.doctor_name:
            llm_entities.pop("doctor_name", None)
            llm_entities.pop("department_or_specialisation", None)
    for key in _ENTITY_PASSTHROUGH:
        if llm_entities.get(key):
            entities[key] = llm_entities[key]
    if llm_entities.get("doctor_name") and not doctor_name:
        doctor_name = str(llm_entities["doctor_name"])
    if llm_entities.get("department_or_specialisation") and not department:
        department = str(llm_entities["department_or_specialisation"])

    # "no" to a list of offered times: stop offering them instead of repeating the list.
    if (
        flow is None
        and state.get("pending_action") is None
        and entities.get("_prior_booking_active")
        and entities.get("_offered_slots")
        and len(english_text.split()) <= 3
        and care_flows.yes_no(english_text, speech_confidence) == "reject"
    ):
        for k in (
            "_offered_slots",
            "_offered_now",
            "_available_slots",
            "preferred_time",
            "time_window",
        ):
            entities.pop(k, None)
        entities["_booking_declined"] = True
        agent_intent = AgentIntent.BOOK_APPOINTMENT

    # "yes" to "Shall I book <closest time>?": take the first time we offered (still read back).
    if (
        flow is None
        and state.get("pending_action") is None
        and entities.get("_prior_booking_active")
        and entities.get("_offered_slots")
        and not slot_index
        and not pref_time
        and len(english_text.split()) <= 6
        and care_flows.yes_no(english_text, speech_confidence) == "confirm"
    ):
        slot_index = 1
        entities.pop("preferred_time", None)
        entities.pop("time_window", None)
        agent_intent = AgentIntent.BOOK_APPOINTMENT

    # A bare yes/no with nothing open to answer is not a new request (never re-triggers a write).
    if (
        flow is None
        and state.get("pending_action") is None
        and not entities.get("_prior_booking_active")
        and not entities.get("_last_booking_executed")
        and len(english_text.split()) <= 3
        and care_flows.yes_no(english_text, speech_confidence) in {"confirm", "reject"}
    ):
        agent_intent = AgentIntent.SMALL_TALK

    # ---- open care flow / one-turn offer ------------------------------------------------------
    filler_turn = is_filler(english_text)
    if flow is not None:
        ftype = flow["type"]
        f_int = care_flows.flow_intent(flow)
        if ftype in care_flows.MULTI_STEP_FLOWS:
            switch = (
                det_intent in _INTENT_SWITCHES
                and det_intent != f_int
                and len(english_text.split()) <= 12
                and bool(_REQUEST_FORM_RE.match(english_text.strip()))
            )
            choice_switch = (
                _choice_step_switch(
                    flow, f_int, agent_intent, english_text, doctor_name, department
                )
                if choice_step
                else None
            )
            if choice_switch is not None:
                flow = None
                agent_intent = choice_switch
                if choice_switch == AgentIntent.SYMPTOM_TRIAGE:
                    entities["symptom_text"] = english_text
            elif (
                flow["step"] == "confirm"
                and care_flows.yes_no(english_text, speech_confidence) == "ambiguous"
                and (
                    bool(_SYMPTOM_MENTION_RE.search(english_text))
                    or (det_intent in _CONFIRM_ESCAPE_INTENTS and det_intent != f_int)
                )
            ):
                # Waiting for "yes" but the patient moved on: set the request aside (unsent)
                # instead of repeating "please say yes or no".
                flow = None
                entities["_flow_dropped"] = ftype
                agent_intent = (
                    AgentIntent.SYMPTOM_TRIAGE
                    if _SYMPTOM_MENTION_RE.search(english_text)
                    and det_intent not in _CONFIRM_ESCAPE_INTENTS
                    else det_intent
                )
                if agent_intent == AgentIntent.SYMPTOM_TRIAGE:
                    entities["symptom_text"] = english_text
            elif (det_intent in _FLOW_INTERRUPTS or switch) and not care_flows.hard_cancel(
                english_text
            ):
                flow = None
            else:
                agent_intent = f_int
                if filler_turn:
                    entities["_filler"] = True
        elif filler_turn or is_social(english_text):
            agent_intent = AgentIntent.SMALL_TALK
            entities["_filler"] = True
        elif ftype == "triage_offer":
            decision = care_flows.triage_offer_decision(flow, english_text, speech_confidence)
            flow = None
            if decision and decision["action"] == "book":
                doc = decision["doctor"]
                entities.update(
                    {
                        "_doctor_id": doc["doctor_id"],
                        "_doctor_name": doc["full_name"],
                        "_prior_booking_active": True,
                        "department_or_specialisation": doc.get("department_name"),
                    }
                )
                for k in ("doctor_name", "_searched_doctors", "_available_slots", "_offered_slots"):
                    entities.pop(k, None)
                agent_intent = AgentIntent.BOOK_APPOINTMENT
            elif decision and decision["action"] == "consult":
                seed = {"doctor": decision["doctor"]}
                if decision.get("mode"):
                    seed["mode"] = decision["mode"]
                flow = care_flows.new_flow("consult", "doctor", seed)
                agent_intent = AgentIntent.REQUEST_CONSULTATION
            elif decision and decision["action"] == "decline":
                entities["_declined"] = True
                agent_intent = AgentIntent.SMALL_TALK
        else:
            verdict = care_flows.yes_no(english_text, speech_confidence)
            wants = verdict == "confirm" or (
                ftype == "reply_offer" and "reply" in english_text.lower()
            )
            if wants:
                agent_intent = f_int
            elif verdict == "reject":
                flow = None
                entities["_declined"] = True
                agent_intent = AgentIntent.SMALL_TALK
            else:
                flow = None

    # "all my documents", "my report and prescription": a records request, not a FAQ.
    if (
        flow is None
        and len(care_flows.record_kinds(english_text)) >= 2
        and re.search(r"\b(my|mine|download|show|give|send|see)\b", english_text, re.IGNORECASE)
    ):
        agent_intent = AgentIntent.CHECK_LAB_RESULTS

    base_intent = legacy_assistant_intent(agent_intent, english_text)

    # "I need a cardiologist appointment" is a booking request, not a directory search.
    if (
        _BOOKING_CUE_RE.search(english_text)
        and base_intent
        in {
            AssistantIntent.SEARCH_DOCTORS,
            AssistantIntent.CHECK_AVAILABILITY,
            AssistantIntent.GENERAL_GUIDANCE,
        }
        and agent_intent
        in {AgentIntent.FIND_DOCTOR, AgentIntent.GENERAL_GUIDANCE, AgentIntent.BOOK_APPOINTMENT}
        and not _MY_APPOINTMENT_RE.search(english_text)
        and not any(m in english_text.lower() for m in _FAQ_MARKERS)
    ):
        base_intent = AssistantIntent.BOOK_APPOINTMENT
        agent_intent = AgentIntent.BOOK_APPOINTMENT

    # Carry forward active multi-turn booking answers.
    prior_booking_active = bool(entities.get("_prior_booking_active"))
    offered_doctors: list[dict[str, Any]] = entities.get("_offered_doctors") or []
    offered_pick = (
        _match_offered_doctor(offered_doctors, english_text, slot_index)
        if offered_doctors and not entities.get("_doctor_id") and not doctor_name
        else None
    )
    has_booking_slots = any(
        [doctor_name, department, pref_date, pref_time, time_window, slot_index, offered_pick]
    )
    looks_like_faq = "?" in english_text or any(m in english_text.lower() for m in _FAQ_MARKERS)
    if (
        prior_booking_active
        and flow is None
        and agent_intent == AgentIntent.SMALL_TALK
        and filler_turn
    ):
        # "umm... wait" mid-booking: keep the booking and gently ask the open question again.
        agent_intent = AgentIntent.BOOK_APPOINTMENT
        base_intent = AssistantIntent.BOOK_APPOINTMENT
        entities["_filler"] = True
    elif (
        prior_booking_active
        and has_booking_slots
        and not looks_like_faq
        and agent_intent in _BOOKING_CARRY_INTENTS
    ):
        agent_intent = AgentIntent.BOOK_APPOINTMENT
        base_intent = AssistantIntent.BOOK_APPOINTMENT

    entities["_assistant_intent"] = base_intent.value

    # A fresh directory question must not be narrowed to a doctor chosen earlier unless named.
    if base_intent == AssistantIntent.SEARCH_DOCTORS and not doctor_name:
        for stale_key in (
            "doctor_name",
            "_doctor_id",
            "_doctor_name",
            "_searched_doctors",
            "_offered_doctors",
            "_offered_slots",
            "_offered_now",
            "_available_slots",
        ):
            entities.pop(stale_key, None)

    # Apply newly extracted entities cleanly over any carried-over draft fields.
    if offered_pick is not None:
        entities["_doctor_id"] = offered_pick["doctor_id"]
        entities["_doctor_name"] = offered_pick["full_name"]
        entities["_department_id"] = offered_pick.get("department_id")
        entities.pop("_offered_doctors", None)
        entities.pop("_offered_slots", None)
        entities.pop("_offered_now", None)
        slot_index = None
    if doctor_name:
        previous_name = entities.get("doctor_name") or entities.get("_doctor_name")
        if (resolved_en.doctor_name or resolved_raw.doctor_name) and not (
            resolved_en.department_or_specialisation or resolved_raw.department_or_specialisation
        ):
            # A new named clinician is its own directory search. The department from a
            # previous symptom suggestion must not exclude the clinician the patient chose.
            department = None
            entities.pop("department_or_specialisation", None)
        if previous_name and previous_name.lower() != doctor_name.lower():
            for stale_key in (
                "_doctor_id",
                "_doctor_name",
                "_searched_doctors",
                "_available_slots",
                "_offered_doctors",
                "_offered_slots",
                "_offered_now",
            ):
                entities.pop(stale_key, None)
        entities["doctor_name"] = doctor_name
    if department:
        if (
            entities.get("department_or_specialisation")
            and entities["department_or_specialisation"].lower() != department.lower()
        ):
            for stale_key in (
                "_doctor_id",
                "_doctor_name",
                "_searched_doctors",
                "_available_slots",
                "_offered_doctors",
                "_offered_slots",
                "_offered_now",
            ):
                entities.pop(stale_key, None)
        entities["department_or_specialisation"] = department
    if pref_date:
        new_date_iso = pref_date.isoformat()
        if entities.get("preferred_date") != new_date_iso:
            entities.pop("_available_slots", None)
        entities["preferred_date"] = new_date_iso
    if pref_date or pref_time or time_window:
        entities.pop("_offered_slots", None)
        entities.pop("_offered_now", None)
    if pref_time:
        entities["preferred_time"] = pref_time
        entities.pop("time_window", None)
    elif time_window:
        entities["time_window"] = list(time_window)
        entities.pop("preferred_time", None)
    if slot_index is not None:
        entities["slot_index"] = slot_index
    else:
        entities.pop("slot_index", None)

    pending_action = state.get("pending_action")
    approval_status = state.get("approval_status", "none")

    if pending_action is not None:
        p_type = str(pending_action.get("action_type") or "BOOK_APPOINTMENT")
        # A plain "yes, book it" (in any language) answers the read-back; entities the model
        # guessed from history must not turn it into a new search.
        plain_yes = "confirm" in {
            care_flows.yes_no(raw_text, speech_confidence),
            care_flows.yes_no(english_text, speech_confidence),
        } and not (pref_date or pref_time or time_window)
        if p_type == "BOOK_APPOINTMENT" and entities.get("_auto_book_open_slot"):
            if not doctor_name and not department:
                entities["_doctor_id"] = str(pending_action["doctor_id"])
                entities["_doctor_name"] = pending_action.get("doctor_name")
            entities["_supersede_pending"] = True
            pending_action = None
            approval_status = "none"
        elif (
            p_type == "BOOK_APPOINTMENT"
            and not plain_yes
            and _did_booking_change(
                pending_action,
                doctor_name=doctor_name,
                department=department,
                preferred_date=pref_date.isoformat() if pref_date else None,
                preferred_time=pref_time,
                slot_index=slot_index,
                time_window=time_window,
            )
        ):
            if doctor_name is None and pending_action.get("doctor_id") and not department:
                entities["_doctor_id"] = str(pending_action["doctor_id"])
                entities["_doctor_name"] = pending_action.get("doctor_name")
            if pref_date is None and isinstance(pending_action.get("scheduled_at_utc"), str):
                entities["preferred_date"] = _local_date_iso(pending_action["scheduled_at_utc"])
            entities["_supersede_pending"] = True
            pending_action = None
            approval_status = "none"
            agent_intent = AgentIntent.BOOK_APPOINTMENT
            entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value
        else:
            reply_cls = ToolPermissionPolicy.classify_confirmation_reply(
                raw_text, speech_confidence=speech_confidence
            )
            if reply_cls == "ambiguous" and english_text != raw_text:
                reply_cls = ToolPermissionPolicy.classify_confirmation_reply(
                    english_text, speech_confidence=speech_confidence
                )

            if reply_cls == "confirm":
                approval_status = "confirmed"
                agent_intent = _PEND_ACTION_TO_AGENT_INTENT.get(
                    p_type, AgentIntent.BOOK_APPOINTMENT
                )
                entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value
            elif reply_cls == "reject":
                approval_status = "rejected"
                agent_intent = _PEND_ACTION_TO_AGENT_INTENT.get(
                    p_type, AgentIntent.BOOK_APPOINTMENT
                )
                entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value
            elif agent_intent in _PENDING_AMBIGUOUS_INTENTS and not any(
                m in english_text.lower()
                for m in (
                    "hours",
                    "visiting",
                    "insurance",
                    "billing",
                    "policy",
                    "policies",
                    "location",
                    "floor",
                    "documents",
                )
            ):
                entities["_ambiguous_pending_reply"] = True
                agent_intent = _PEND_ACTION_TO_AGENT_INTENT.get(
                    p_type, AgentIntent.BOOK_APPOINTMENT
                )
                entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value

    elif entities.get("_last_booking_executed") and (
        ToolPermissionPolicy.classify_confirmation_reply(
            raw_text, speech_confidence=speech_confidence
        )
        == "confirm"
    ):
        # Repeated "yes" after the booking already succeeded: never book again.
        entities["_repeat_confirm_after_booking"] = True
        agent_intent = AgentIntent.BOOK_APPOINTMENT
        entities["_assistant_intent"] = AssistantIntent.BOOK_APPOINTMENT.value

    if flow is not None:
        entities["_flow"] = flow
    subtasks = AgentPlanner.build_subtask_plan(agent_intent)
    return {
        "current_intent": agent_intent.value,
        "current_task": agent_intent.value.replace("_", " ").title(),
        "extracted_entities": entities,
        "remaining_subtasks": subtasks,
        "pending_action": pending_action,
        "approval_status": approval_status,
        "safety_flagged": False,
    }


def _plan_booking_step(
    state: AgentState,
    context_summary: dict[str, Any],
    timezone_name: str,
    reference_now: datetime | None = None,
) -> dict[str, Any]:
    entities = dict(state.get("extracted_entities") or {})
    approval_status = state.get("approval_status", "none")
    pending = state.get("pending_action")

    if approval_status == "confirmed" and pending is not None:
        return {
            "tool": {
                "name": "confirm_appointment_booking",
                "args": {
                    "doctor_id": str(pending["doctor_id"]),
                    "scheduled_at": pending["scheduled_at_utc"],
                    "journey_id": state.get("journey_id"),
                    "duration_minutes": pending.get("duration_minutes", 30),
                    "reason_for_visit": pending.get("reason_for_visit"),
                },
            }
        }

    if approval_status == "rejected":
        return {
            "final_response": (
                "Understood. I have cancelled that pending booking request and did not "
                "schedule an appointment."
            ),
        }

    if entities.get("_ambiguous_pending_reply") and pending is not None:
        return {
            "needs_clarification": True,
            "final_response": _pending_reminder(pending),
        }

    if context_summary.get("journey_status") == JourneyStatus.INTERRUPTED.value:
        return {
            "final_response": (
                "Your current patient journey is paused/interrupted. Please resume your "
                "journey on the Journey Tracker before booking an appointment."
            ),
        }

    doc_id = entities.get("_doctor_id")
    if not doc_id:
        if entities.get("_searched_doctors") is not None:
            return {}
        if not entities.get("doctor_name") and not entities.get("department_or_specialisation"):
            if symptom := entities.get("symptom_text"):
                return {"tool": {"name": "match_symptoms_to_doctors", "args": {"text": symptom}}}
            return {
                "needs_clarification": True,
                "final_response": (
                    "Happy to book that. What is the visit for? Tell me the problem, for example "
                    "head pain or a skin rash, and I will suggest the right doctor. If you "
                    "already know the doctor or department, just say the name."
                ),
            }
        return {
            "tool": {
                "name": "search_doctors",
                "args": {
                    "specialisation_or_department": entities.get("department_or_specialisation"),
                    "doctor_name": entities.get("doctor_name"),
                },
            }
        }

    pref_date = entities.get("preferred_date")
    any_day = bool(entities.get("_booking_flexible") and not pref_date)
    if not pref_date and not any_day:
        doc_label = entities.get("_doctor_name") or "this doctor"
        return {
            "needs_clarification": True,
            "final_response": (
                f"What date and time would you prefer for your visit with {doc_label}?"
            ),
        }

    slots = entities.get("_available_slots")
    if slots is None:
        start_date = (
            pref_date
            or (reference_now or datetime.now(ZoneInfo(timezone_name)))
            .astimezone(ZoneInfo(timezone_name))
            .date()
            .isoformat()
        )
        args = {"target_date": start_date, "doctor_id": doc_id}
        if any_day:
            args["search_days"] = 30
        if entities.get("_auto_book_open_slot"):
            args["reuse_upcoming_booking"] = True
        return {
            "tool": {
                "name": "check_available_slots",
                "args": args,
            }
        }

    if not slots:
        doc_label = entities.get("_doctor_name") or "this doctor"
        if any_day:
            return {"final_response": f"{doc_label} has no open times in the next 30 days."}
        return {
            "final_response": (
                f"No appointment slots are available on {pref_date} for {doc_label}. "
                "Please pick another date."
            ),
        }

    offered: list[str] = entities.get("_offered_slots") or []
    slot_index = entities.get("slot_index")
    chosen_slot: dict[str, Any] | None = None
    alternatives: list[dict[str, Any]] = []
    if slot_index and offered and 1 <= slot_index <= len(offered):
        # "the second one" refers to the list we just read out, in the order we read it.
        chosen_slot = next((x for x in slots if x["scheduled_at"] == offered[slot_index - 1]), None)
    if chosen_slot is None:
        chosen_slot, alternatives = _match_preferred_slot(
            slots,
            preferred_time=entities.get("preferred_time"),
            time_window=entities.get("time_window"),
            slot_index=None if offered else slot_index,
            timezone_name=timezone_name,
        )
    if chosen_slot is None:
        doc_label = entities.get("_doctor_name") or slots[0]["doctor_name"]
        shown = alternatives[:_MAX_OFFERED_SLOTS]
        day_label = _format_when(shown[0]["scheduled_at"]).split(" at ")[0] if shown else pref_date
        update: dict[str, Any] = {}
        _offer_slots(update, shown)
        if entities.get("preferred_time"):
            return {
                "needs_clarification": True,
                "entities_update": update,
                "final_response": (
                    f"{doc_label} is already booked at that time on {day_label}. The closest "
                    f"open times are {_format_slot_list(alternatives, limit=3)}. "
                    f"Shall I book {slot_labels(shown[:1])[0]} for you, or would another time "
                    "suit you better?"
                ),
            }
        return {
            "needs_clarification": True,
            "entities_update": update,
            "final_response": (
                f"{doc_label} has these open times on {day_label}: "
                f"{_format_slot_list(alternatives)}. Which would you prefer?"
            ),
        }

    return {
        "tool": {
            "name": (
                "confirm_appointment_booking"
                if entities.get("_auto_book_open_slot")
                else "create_pending_booking"
            ),
            "args": {
                "doctor_id": chosen_slot["doctor_id"],
                "scheduled_at": chosen_slot["scheduled_at"],
                "journey_id": state.get("journey_id"),
                "duration_minutes": chosen_slot.get("duration_minutes", 30),
                "reason_for_visit": entities.get("reason_for_visit")
                or "Scheduled via AI assistant",
            },
        }
    }


def _build_confirmed_tool_call(state: AgentState) -> dict[str, Any] | None:
    pending = state.get("pending_action")
    if not pending:
        return None
    action_type = str(pending.get("action_type") or "")
    payload = dict(pending.get("payload") or {})

    if action_type == "BOOK_APPOINTMENT":
        return {
            "name": "confirm_appointment_booking",
            "args": {
                "doctor_id": str(pending["doctor_id"]),
                "scheduled_at": pending["scheduled_at_utc"],
                "journey_id": state.get("journey_id"),
                "duration_minutes": pending.get("duration_minutes", 30),
                "reason_for_visit": pending.get("reason_for_visit"),
            },
        }
    if action_type == "CANCEL_APPOINTMENT":
        return {
            "name": "cancel_appointment",
            "args": {"appointment_id": str(pending["appointment_id"])},
        }
    if action_type == "RESCHEDULE_APPOINTMENT":
        return {
            "name": "reschedule_appointment",
            "args": {
                "appointment_id": str(pending["appointment_id"]),
                "new_scheduled_at": pending["scheduled_at_utc"],
                "new_doctor_id": pending.get("doctor_id"),
                "reason_for_visit": pending.get("reason_for_visit"),
            },
        }
    if action_type == "SUBMIT_REGISTRATION":
        return {"name": "submit_registration", "args": payload}
    if action_type == "CHECK_IN_VISIT":
        return {"name": "check_in_patient", "args": payload}
    if action_type == "UPDATE_PATIENT_PROFILE":
        return {"name": "update_patient_profile", "args": payload}
    return None


def _plan_cancel_or_reschedule_step(
    state: AgentState, intent: AgentIntent, timezone_name: str
) -> dict[str, Any]:
    entities = dict(state.get("extracted_entities") or {})
    appts = entities.get("_appointments")
    if appts is None:
        return {"tool": {"name": "get_patient_appointments", "args": {}}}

    active = [a for a in appts if a.get("status") in {"confirmed", "pending"}]
    if not active:
        return {
            "final_response": "You have no active upcoming appointments to update.",
        }
    target_appt = active[0]

    if intent == AgentIntent.CANCEL_APPOINTMENT:
        return {
            "stage_pending": {
                "action_type": "CANCEL_APPOINTMENT",
                "appointment_id": target_appt["appointment_id"],
                "doctor_id": target_appt["doctor_id"],
                "scheduled_at_utc": target_appt["scheduled_at"],
                "payload": {"appointment_id": target_appt["appointment_id"]},
            },
            "final_response": (
                f"I can cancel your appointment on {_format_when(target_appt['scheduled_at'])}. "
                "Nothing changes until you confirm. Shall I go ahead and cancel it?"
            ),
        }

    # RESCHEDULE_APPOINTMENT workflow
    pref_date = entities.get("preferred_date")
    if not pref_date:
        return {
            "needs_clarification": True,
            "final_response": (
                "What new date and time would you prefer for rescheduling your appointment?"
            ),
        }
    slots = entities.get("_available_slots")
    if slots is None:
        return {
            "tool": {
                "name": "check_available_slots",
                "args": {
                    "target_date": pref_date,
                    "doctor_id": target_appt["doctor_id"],
                },
            }
        }
    if not slots:
        return {
            "final_response": (
                f"No open slots were found on {pref_date} to reschedule. Please pick another day."
            ),
        }
    chosen_slot, alternatives = _match_preferred_slot(
        slots,
        preferred_time=entities.get("preferred_time"),
        time_window=entities.get("time_window"),
        slot_index=entities.get("slot_index"),
        timezone_name=timezone_name,
    )
    if chosen_slot is None:
        alt_labels = ", ".join(_format_slot_label(s["scheduled_at"]) for s in alternatives[:5])
        return {
            "needs_clarification": True,
            "final_response": (
                f"That requested time is unavailable on {pref_date}. "
                f"Available slots are: {alt_labels}. Which would you prefer?"
            ),
        }
    return {
        "stage_pending": {
            "action_type": "RESCHEDULE_APPOINTMENT",
            "appointment_id": target_appt["appointment_id"],
            "doctor_id": chosen_slot["doctor_id"],
            "doctor_name": chosen_slot["doctor_name"],
            "scheduled_at_utc": chosen_slot["scheduled_at"],
            "payload": {
                "appointment_id": target_appt["appointment_id"],
                "new_scheduled_at": chosen_slot["scheduled_at"],
                "new_doctor_id": chosen_slot["doctor_id"],
            },
        },
        "final_response": (
            f"{chosen_slot['doctor_name']} is available on "
            f"{_format_when(chosen_slot['scheduled_at'])}. "
            "Shall I move your appointment to that time? Nothing changes until you confirm."
        ),
    }


def _plan_journey_action_step(state: AgentState, intent: AgentIntent) -> dict[str, Any]:
    entities = dict(state.get("extracted_entities") or {})
    if intent == AgentIntent.CHECK_IN_VISIT:
        reg_status = entities.get("_reg_status")
        if reg_status is None:
            return {"tool": {"name": "get_registration_status", "args": {}}}
        v_status = str(reg_status.get("verification_status") or "not_submitted")
        if v_status != "verified":
            return {
                "final_response": (
                    "Your hospital registration must be verified by staff before you can check "
                    f"in (current status: {v_status})."
                )
            }
        appts = entities.get("_appointments")
        if appts is None:
            return {"tool": {"name": "get_patient_appointments", "args": {}}}
        active = [a for a in appts if a.get("status") in {"confirmed", "pending"}]
        appt_id = active[0]["appointment_id"] if active else None
        return {
            "stage_pending": {
                "action_type": "CHECK_IN_VISIT",
                "appointment_id": appt_id,
                "payload": {
                    "appointment_id": appt_id,
                    "journey_id": state.get("journey_id"),
                },
            },
            "final_response": (
                "Your registration is verified. Please confirm below or reply 'Confirm' "
                "to complete your hospital visit check-in."
            ),
        }

    if intent == AgentIntent.UPDATE_PROFILE:
        fields = _extract_profile_update_fields(state["user_input"])
        if not fields:
            return {
                "needs_clarification": True,
                "final_response": (
                    "Which profile setting would you like to update (phone number, preferred "
                    "language, or address)?"
                ),
            }
        preview = ", ".join(f"{k}={v}" for k, v in fields.items())
        return {
            "stage_pending": {
                "action_type": "UPDATE_PATIENT_PROFILE",
                "payload": fields,
            },
            "final_response": (
                f"I will update your profile: {preview}. Nothing changes until you confirm. "
                "Shall I go ahead?"
            ),
        }

    return {}


def _is_real_llm(llm_provider: LLMProvider | None) -> bool:
    return llm_provider is not None and not isinstance(llm_provider, MockLLMProvider)


def _plan_care_turn(
    state: AgentState, cfg: dict[str, Any], entities: dict[str, Any], intent: AgentIntent
) -> dict[str, Any]:
    """Run a care-coordination intent through its dialogue (reads, slot filling, writes)."""
    fc = care_flows.FlowContext(
        registry=cfg["registry"],
        ctx=cfg["ctx"],
        text=state["normalized_english_input"],
        speech_confidence=cfg.get("speech_confidence"),
        timezone_name=cfg.get("timezone_name", "Asia/Kolkata"),
        reference_now=cfg.get("reference_now"),
    )
    flow = care_flows.live_flow(entities.pop("_flow", None))
    result = care_flows.dispatch(intent, fc, flow, entities)
    entities.update(result.entities_update)
    if result.flow is not None:
        entities["_flow"] = result.flow
    entities["_skip_llm_rewrite"] = True
    update: dict[str, Any] = {
        "extracted_entities": entities,
        "final_response": result.reply,
        "needs_clarification": result.reply.rstrip().endswith("?"),
    }
    if fc.records:
        update["tool_results"] = [*state["tool_results"], *fc.records]
        update["executed_tools"] = [
            *state["executed_tools"],
            *({"tool_name": r["tool"], "arguments": {}} for r in fc.records),
        ]
        update["step_count"] = state["step_count"] + len(fc.records)
        update["activity_status"] = [*state["activity_status"], *fc.activities]
        ok = [r["tool"] for r in fc.records if r["success"]]
        if ok:
            update["last_successful_operation"] = ok[-1]
    if result.safety_flagged:
        update["safety_flagged"] = True
    return update


def _plan_knowledge_call(
    state: AgentState,
    entities: dict[str, Any],
    intent: AgentIntent,
    llm_provider: LLMProvider | None,
) -> dict[str, Any] | None:
    """Ground an informational turn: FAQ evidence first, whole topic text when an LLM can use it."""
    names = [r["tool"] for r in state["tool_results"]]
    question = state["normalized_english_input"]
    topics = suggest_topics(question, limit=1)
    real = _is_real_llm(llm_provider)
    if "search_hospital_faq" not in names and "get_hospital_knowledge" not in names:
        if real and topics and intent == AgentIntent.GENERAL_GUIDANCE:
            return {"name": "get_hospital_knowledge", "args": {"topic": topics[0]}}
        return {"name": "search_hospital_faq", "args": {"query": question}}
    last_faq = next(
        (r for r in reversed(state["tool_results"]) if r["tool"] == "search_hospital_faq"), None
    )
    if (
        real
        and topics
        and "get_hospital_knowledge" not in names
        and last_faq is not None
        and not (last_faq.get("result") or {}).get("sufficient_evidence")
    ):
        return {"name": "get_hospital_knowledge", "args": {"topic": topics[0]}}
    return None


def _llm_answer(
    state: AgentState, cfg: dict[str, Any], entities: dict[str, Any], knowledge_text: str
) -> dict[str, Any] | None:
    """Spoken answer composed by the LLM from approved topic text (or none: conversational)."""
    provider: LLMProvider | None = cfg.get("llm_provider")
    if not _is_real_llm(provider):
        return None
    try:
        answer = provider.answer_question(  # type: ignore[union-attr]
            system_prompt=build_system_prompt(cfg.get("context_summary", {})),
            history=cfg.get("history", []),
            question=state["user_input"],
            knowledge_text=knowledge_text,
            language=state["conversation_language"],
            context_summary=cfg.get("context_summary", {}),
        )
    except ExternalServiceError:
        return None
    if not answer:
        return None
    entities["_skip_llm_rewrite"] = True
    entities["_skip_translation"] = True
    if "front desk" in answer.lower():
        entities["_flow"] = care_flows.new_flow(
            "frontdesk_offer",
            "offer",
            {
                "queue": "front_desk",
                "body": f"Could you help me with this: {state['user_input']}"[:600],
            },
        )
    return {"extracted_entities": entities, "final_response": answer}


def _missing_info_reply(
    state: AgentState, entities: dict[str, Any], general: bool
) -> dict[str, Any]:
    """Honest 'not in our information' answer that offers a real next step."""
    question = state["normalized_english_input"].strip()
    entities["_skip_llm_rewrite"] = True
    entities["_skip_translation"] = False
    entities["_flow"] = care_flows.new_flow(
        "frontdesk_offer",
        "offer",
        {"queue": "front_desk", "body": f"Could you help me with this question: {question}"[:600]},
    )
    reply = (
        care_flows.NOT_SURE_TEXT
        if general
        else get_insufficient_rag_message(state["conversation_language"])
    )
    return {"extracted_entities": entities, "final_response": reply}


def plan_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Select the next bounded tool invocation or return the drafted answer."""
    cfg = _cfg(config)
    context_summary: dict[str, Any] = cfg.get("context_summary", {})
    timezone_name: str = cfg.get("timezone_name", "Asia/Kolkata")
    llm_provider: LLMProvider | None = cfg.get("llm_provider")

    entities = dict(state.get("extracted_entities") or {})
    entities.pop("_next_tool_call", None)

    if state.get("final_response"):
        return {"extracted_entities": entities}

    if state["step_count"] >= state["max_steps"]:
        return {
            "extracted_entities": entities,
            "final_response": (
                state.get("last_error")
                or "I could not finish processing within the allowed reasoning steps. "
                "Please clarify or retry your request."
            ),
        }

    base_intent = AssistantIntent(
        entities.get("_assistant_intent") or AssistantIntent.GENERAL_GUIDANCE.value
    )
    agent_intent = AgentIntent(state.get("current_intent") or AgentIntent.GENERAL_GUIDANCE.value)

    if state.get("approval_status") == "confirmed" and state.get("pending_action") is not None:
        confirmed_call = _build_confirmed_tool_call(state)
        if confirmed_call is not None and not AgentPlanner.is_duplicate_tool_call(
            executed_tools=state["executed_tools"],
            tool_name=confirmed_call["name"],
            arguments=confirmed_call["args"],
        ):
            entities["_next_tool_call"] = confirmed_call
            return {"extracted_entities": entities}

    if state.get("approval_status") == "rejected":
        return {
            "extracted_entities": entities,
            "final_response": (
                "Understood. I have cancelled that pending request and did not schedule or "
                "modify an appointment."
            ),
        }

    if entities.get("_ambiguous_pending_reply") and state.get("pending_action") is not None:
        return {
            "extracted_entities": entities,
            "needs_clarification": True,
            "final_response": _pending_reminder(state["pending_action"]),
        }

    if entities.get("_repeat_confirm_after_booking"):
        return {
            "extracted_entities": entities,
            "approval_status": "executed",
            "last_successful_operation": "confirm_appointment_booking",
            "final_response": _already_booked_reply(cfg["ctx"]),
        }

    if agent_intent in care_flows.CARE_INTENTS:
        return _plan_care_turn(state, cfg, entities, agent_intent)

    if agent_intent in {AgentIntent.CANCEL_APPOINTMENT, AgentIntent.RESCHEDULE_APPOINTMENT}:
        cr_plan = _plan_cancel_or_reschedule_step(state, agent_intent, timezone_name)
        if "tool" in cr_plan:
            tc = cr_plan["tool"]
            if not AgentPlanner.is_duplicate_tool_call(
                executed_tools=state["executed_tools"],
                tool_name=tc["name"],
                arguments=tc["args"],
            ):
                entities["_next_tool_call"] = tc
                return {"extracted_entities": entities}
        if "stage_pending" in cr_plan:
            activities = [*state["activity_status"]]
            if "Waiting for your confirmation..." not in activities:
                activities.append("Waiting for your confirmation...")
            return {
                "extracted_entities": entities,
                "pending_action": cr_plan["stage_pending"],
                "approval_status": "awaiting_confirmation",
                "activity_status": activities,
                "final_response": cr_plan["final_response"],
            }
        if "final_response" in cr_plan:
            return {
                "extracted_entities": entities,
                "needs_clarification": bool(cr_plan.get("needs_clarification", False)),
                "final_response": cr_plan["final_response"],
            }

    if agent_intent in {AgentIntent.CHECK_IN_VISIT, AgentIntent.UPDATE_PROFILE}:
        j_plan = _plan_journey_action_step(state, agent_intent)
        if "tool" in j_plan:
            tc = j_plan["tool"]
            if not AgentPlanner.is_duplicate_tool_call(
                executed_tools=state["executed_tools"],
                tool_name=tc["name"],
                arguments=tc["args"],
            ):
                entities["_next_tool_call"] = tc
                return {"extracted_entities": entities}
        if "stage_pending" in j_plan:
            activities = [*state["activity_status"]]
            if "Waiting for your confirmation..." not in activities:
                activities.append("Waiting for your confirmation...")
            return {
                "extracted_entities": entities,
                "pending_action": j_plan["stage_pending"],
                "approval_status": "awaiting_confirmation",
                "activity_status": activities,
                "final_response": j_plan["final_response"],
            }
        if "final_response" in j_plan:
            return {
                "extracted_entities": entities,
                "needs_clarification": bool(j_plan.get("needs_clarification", False)),
                "final_response": j_plan["final_response"],
            }

    if agent_intent == AgentIntent.CHECK_NOTIFICATIONS and not state["executed_tools"]:
        entities["_next_tool_call"] = {"name": "get_patient_notifications", "args": {}}
        return {"extracted_entities": entities}

    if entities.pop("_booking_declined", None):
        return {
            "extracted_entities": entities,
            "approval_status": "rejected",
            "needs_clarification": True,
            "final_response": (
                "Okay, I will not book that. Would you like another day, another doctor, "
                "or something else?"
            ),
        }

    if agent_intent == AgentIntent.BOOK_APPOINTMENT:
        booking_plan = _plan_booking_step(
            state, context_summary, timezone_name, cfg.get("reference_now")
        )
        if "tool" in booking_plan:
            tool_call = booking_plan["tool"]
            if not AgentPlanner.is_duplicate_tool_call(
                executed_tools=state["executed_tools"],
                tool_name=tool_call["name"],
                arguments=tool_call["args"],
            ):
                entities["_next_tool_call"] = tool_call
                if (
                    entities.get("_auto_book_open_slot")
                    and tool_call["name"] == "confirm_appointment_booking"
                ):
                    return {"extracted_entities": entities, "approval_status": "confirmed"}
                return {"extracted_entities": entities}
        if "final_response" in booking_plan:
            entities.update(booking_plan.get("entities_update") or {})
            reply = booking_plan["final_response"]
            if cfg.get("ctx") is not None and entities.get("_offered_now"):
                reply += appointment_directions(cfg["ctx"].db, entities.get("_doctor_id"))
            if entities.get("_filler") and booking_plan.get("needs_clarification"):
                reply = f"Take your time. {reply}"
            return {
                "extracted_entities": entities,
                "needs_clarification": bool(booking_plan.get("needs_clarification", False)),
                "final_response": reply,
            }

    if agent_intent in {AgentIntent.GENERAL_GUIDANCE, AgentIntent.RETRIEVE_HOSPITAL_INFO}:
        knowledge_call = _plan_knowledge_call(state, entities, agent_intent, llm_provider)
        if knowledge_call is not None:
            entities["_next_tool_call"] = knowledge_call
            return {"extracted_entities": entities}
        if state["tool_results"]:
            return {"extracted_entities": entities}

    if base_intent == AssistantIntent.SEARCH_DOCTORS and not state["executed_tools"]:
        entities["_next_tool_call"] = {
            "name": "search_doctors",
            "args": {
                "specialisation_or_department": entities.get("department_or_specialisation"),
                "doctor_name": entities.get("doctor_name"),
            },
        }
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_AVAILABILITY:
        if (
            (entities.get("department_or_specialisation") or entities.get("doctor_name"))
            and entities.get("_searched_doctors") is None
            and not entities.get("_doctor_id")
        ):
            entities["_next_tool_call"] = {
                "name": "search_doctors",
                "args": {
                    "specialisation_or_department": entities.get("department_or_specialisation"),
                    "doctor_name": entities.get("doctor_name"),
                },
            }
            return {"extracted_entities": entities}
        if entities.get("_available_slots") is None:
            tz = ZoneInfo(timezone_name)
            tomorrow = (datetime.now(tz).date() + timedelta(days=1)).isoformat()
            target_date = entities.get("preferred_date") or tomorrow
            entities["preferred_date"] = target_date
            entities["_next_tool_call"] = {
                "name": "check_available_slots",
                "args": {
                    "target_date": target_date,
                    "doctor_id": entities.get("_doctor_id"),
                },
            }
            return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_APPOINTMENT and not state["executed_tools"]:
        entities["_next_tool_call"] = {"name": "get_patient_appointments", "args": {}}
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_JOURNEY_STATUS and not state["executed_tools"]:
        entities["_next_tool_call"] = {
            "name": "get_patient_journey",
            "args": {"journey_id": state.get("journey_id")},
        }
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_REGISTRATION_STATUS and not state["executed_tools"]:
        entities["_next_tool_call"] = {"name": "get_registration_status", "args": {}}
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_QUEUE_STATUS and not state["executed_tools"]:
        entities["_next_tool_call"] = {"name": "get_queue_position", "args": {}}
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.DISCHARGE_INSTRUCTIONS and not state["executed_tools"]:
        entities["_next_tool_call"] = {
            "name": "retrieve_approved_discharge_instructions",
            "args": {"requested_language": state["conversation_language"]},
        }
        return {"extracted_entities": entities}

    if base_intent == AssistantIntent.CHECK_FOLLOW_UP and not state["executed_tools"]:
        entities["_next_tool_call"] = {"name": "get_followup_schedule", "args": {}}
        return {"extracted_entities": entities}

    entities["_skip_llm_rewrite"] = True
    return {
        "extracted_entities": entities,
        "final_response": care_flows.CAPABILITIES_TEXT,
    }


def execute_tool_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Execute the queued validated tool through AgentToolRegistry."""
    cfg = _cfg(config)
    registry: AgentToolRegistry = cfg["registry"]
    base_ctx: ToolExecutionContext = cfg["ctx"]

    entities = dict(state.get("extracted_entities") or {})
    next_call = entities.pop("_next_tool_call", None)
    if not next_call:
        return {"extracted_entities": entities}

    tool_name: str = next_call["name"]
    tool_args: dict[str, Any] = next_call.get("args", {})

    explicit_approval = state.get("approval_status") == "confirmed"
    exec_ctx = base_ctx.model_copy(update={"explicit_approval_granted": explicit_approval})

    res = registry.execute(
        tool_name,
        raw_args=tool_args,
        ctx=exec_ctx,
        raise_on_forbidden=True,
    )

    executed = [*state["executed_tools"], {"tool_name": tool_name, "arguments": tool_args}]
    tool_entry: dict[str, Any] = {
        "tool": tool_name,
        "elapsed_ms": res.elapsed_ms,
        "success": res.success,
        "summary": res.summary,
        "result": res.data,
        "error": res.error,
        "error_type": res.error_type,
    }
    results = [*state["tool_results"], tool_entry]
    activities = [*state["activity_status"]]
    if res.activity_label and res.activity_label not in activities:
        activities.append(res.activity_label)
    if res.requires_confirmation and "Waiting for your confirmation..." not in activities:
        activities.append("Waiting for your confirmation...")

    return {
        "extracted_entities": entities,
        "executed_tools": executed,
        "tool_results": results,
        "activity_status": activities,
        "step_count": state["step_count"] + 1,
        "last_successful_operation": (
            tool_name if res.success else state.get("last_successful_operation")
        ),
        "last_error": res.error if not res.success else state.get("last_error"),
        "pending_action": (
            res.pending_action if res.requires_confirmation else state.get("pending_action")
        ),
    }


def _observe_booking_tool(
    state: AgentState,
    latest: dict[str, Any],
    entities: dict[str, Any],
    ctx: ToolExecutionContext | None = None,
) -> dict[str, Any]:
    tool_name = latest["tool"]
    data = latest.get("result") or {}

    if tool_name in {"search_doctors", "match_symptoms_to_doctors"}:
        doctors = data.get("doctors") or []
        if tool_name == "match_symptoms_to_doctors":
            doctors = doctors[:1]
        entities["_searched_doctors"] = doctors
        if not doctors:
            return {
                "extracted_entities": entities,
                "final_response": (
                    "I could not find an active doctor matching that specialty/name. "
                    "Please specify a department (e.g., Cardiology) or view the Doctor Directory."
                ),
            }
        if len(doctors) > 8:
            # Nothing narrowed the search: help choose instead of reading out the whole directory.
            return {
                "extracted_entities": entities,
                "needs_clarification": True,
                "final_response": (
                    "Happy to book that. What is the visit for? Tell me the problem, for example "
                    "head pain or a skin rash, and I will suggest the right doctor. Or name a "
                    "doctor or a department like Cardiology."
                ),
            }
        if len(doctors) > 1:
            # Never pick silently: list the choices and persist them so "the first one" works.
            shown = doctors[:5]
            entities["_offered_doctors"] = [
                {
                    "doctor_id": d["doctor_id"],
                    "full_name": d["full_name"],
                    "department_id": d.get("department_id"),
                }
                for d in shown
            ]
            names = ", ".join(f"{d['full_name']} ({d['specialisation']})" for d in shown)
            return {
                "extracted_entities": entities,
                "needs_clarification": True,
                "final_response": (
                    f"I found {len(doctors)} doctors: {names}. Which doctor would you like to see?"
                ),
            }
        doc = doctors[0]
        entities["_doctor_id"] = doc["doctor_id"]
        entities["_doctor_name"] = doc["full_name"]
        entities["_department_id"] = doc["department_id"]
        return {"extracted_entities": entities}

    if tool_name == "check_available_slots":
        slots = data.get("slots") or []
        entities["_available_slots"] = slots
        if state.get("approval_status") == "failed":
            # Slot went stale between proposal and confirmation: nothing was booked.
            stale = (
                "I could not book that time because it is no longer available, "
                "so no appointment was made."
            )
            reason = state.get("last_error") or ""
            if "outside" in reason or "inactive" in reason:
                stale = f"I could not book that time: {reason} No appointment was made."
            if not slots:
                return {
                    "extracted_entities": entities,
                    "final_response": (
                        f"{stale} There are no other open times on that date. "
                        "Please pick another day."
                    ),
                }
            _offer_slots(entities, slots)
            return {
                "extracted_entities": entities,
                "needs_clarification": True,
                "final_response": (
                    f"{stale} Other open times are: {_format_slot_list(slots)}. "
                    "Which would you prefer?"
                ),
            }
        return {"extracted_entities": entities}

    if tool_name == "create_pending_booking":
        if not data.get("slot_available"):
            alts = data.get("alternative_slots") or []
            msg = (
                "Unfortunately, that slot is unavailable. Open times are: "
                f"{_format_slot_list(alts)}. Which would you prefer?"
                if alts
                else "No appointment slots are available for the requested date."
            )
            if alts:
                _offer_slots(entities, alts)
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "needs_clarification": bool(alts),
                "final_response": msg,
            }
        draft = data.get("pending_action") or {}
        location = appointment_directions(ctx.db, draft.get("doctor_id")) if ctx else ""
        entities.pop("_offered_slots", None)
        entities.pop("_offered_now", None)
        return {
            "extracted_entities": entities,
            "pending_action": draft,
            "approval_status": "awaiting_confirmation",
            "final_response": (
                f"{draft.get('doctor_name') or 'The doctor'} is available on "
                f"{_format_when(str(draft.get('scheduled_at_utc') or ''))}.{location} "
                "I have not booked it yet. Shall I go ahead and book it? "
                "You can also tell me a different date or time."
            ),
        }

    if tool_name == "confirm_appointment_booking":
        if latest.get("success"):
            # Success text is built only from the backend booking result.
            appt = data.get("appointment") or {}
            already = bool(data.get("already_confirmed"))
            prefix = (
                "Your appointment was already booked" if already else "Your appointment is booked"
            )
            if ctx is not None and appt.get("doctor_id") and appt.get("scheduled_at"):
                where = _booked_summary(ctx.db, appt["doctor_id"], appt["scheduled_at"])
            else:
                where = _format_when(appt.get("scheduled_at", ""))
            visit_directions = appointment_directions(ctx.db, appt.get("doctor_id")) if ctx else ""
            check_in = destination(ctx.db, "A-003") if ctx else None
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "current_journey_stage": "APPOINTMENT",
                "journey_id": appt.get("journey_id") or state.get("journey_id"),
                "final_response": (
                    f"{prefix}: {where}.{visit_directions} You will find it under Appointments. "
                    + (f"On arrival, check in first at {check_in}. " if check_in else "")
                    + "Is there anything else I can help you with?"
                ),
            }
        entities.pop("_available_slots", None)
        pending = state.get("pending_action") or {}
        if pending.get("doctor_id"):
            entities["_doctor_id"] = str(pending["doctor_id"])
            entities["_doctor_name"] = pending.get("doctor_name")
        if isinstance(pending.get("scheduled_at_utc"), str):
            entities["preferred_date"] = _local_date_iso(pending["scheduled_at_utc"])
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "last_error": latest.get("error") or "The requested slot is no longer available.",
        }

    return {"extracted_entities": entities}


def _doctor_profile_reply(
    config: RunnableConfig, full_name: str, state: AgentState
) -> dict[str, Any] | None:
    """'Tell me about Dr. X': the doctor's real profile (never invented), then an offer."""
    cfg = _cfg(config)
    if cfg.get("registry") is None or cfg.get("ctx") is None:
        return None
    fc = care_flows.FlowContext(
        registry=cfg["registry"],
        ctx=cfg["ctx"],
        text=state["normalized_english_input"],
        speech_confidence=cfg.get("speech_confidence"),
        timezone_name=cfg.get("timezone_name", "Asia/Kolkata"),
        reference_now=cfg.get("reference_now"),
    )
    entry = fc.call("lookup_doctor_profile", {"doctor_name": full_name})
    docs = (entry.get("result") or {}).get("doctors") or []
    if len(docs) != 1:
        return None
    d = docs[0]
    parts = [f"{doctor_blurb(d)}, is in our {d.get('department_name') or d['specialisation']} team"]
    if d.get("room") or d.get("floor_location"):
        parts.append(f"and sees patients in {d.get('room') or d.get('floor_location')}")
    reply = " ".join(parts) + "."
    if d.get("bio"):
        reply += f" {str(d['bio']).strip()}"
    if d.get("modes"):
        reply += f" Consults are available {modes_phrase(d['modes'])}."
    reply += f" Shall I check {d['full_name']}'s open times, or set up a consult?"
    flow = care_flows.new_flow(
        "triage_offer", "offer", {"doctors": [care_flows.doctor_dict(d)], "symptom": ""}
    )
    return {
        "final_response": reply,
        "tool_results": [*state["tool_results"], *fc.records],
        "_flow": flow,
    }


def observe_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Observe the most recent tool output and either finish or continue planning."""
    ctx: ToolExecutionContext | None = _cfg(config).get("ctx")
    if not state["tool_results"]:
        return {}

    latest = state["tool_results"][-1]
    tool_name = latest["tool"]
    data = latest.get("result") or {}
    entities = dict(state.get("extracted_entities") or {})
    agent_intent = AgentIntent(state.get("current_intent") or AgentIntent.GENERAL_GUIDANCE.value)
    base_intent = AssistantIntent(
        entities.get("_assistant_intent") or AssistantIntent.GENERAL_GUIDANCE.value
    )

    if agent_intent == AgentIntent.BOOK_APPOINTMENT:
        return _observe_booking_tool(state, latest, entities, ctx)

    if tool_name == "search_doctors":
        doctors = data.get("doctors") or []
        entities["_searched_doctors"] = doctors
        if not doctors:
            # A condition or symptom ("who treats diabetes?") is not a department name: match it
            # to the right specialist instead of reporting an empty search.
            cfg = _cfg(config)
            fc = care_flows.FlowContext(
                registry=cfg["registry"],
                ctx=cfg["ctx"],
                text=state["normalized_english_input"],
                speech_confidence=cfg.get("speech_confidence"),
                timezone_name=cfg.get("timezone_name", "Asia/Kolkata"),
                reference_now=cfg.get("reference_now"),
            )
            res = care_flows.triage(fc, state["normalized_english_input"])
            if res.flow is not None:
                entities["_flow"] = res.flow
            entities["_skip_llm_rewrite"] = True
            return {
                "extracted_entities": entities,
                "final_response": res.reply,
                "tool_results": [*state["tool_results"], *fc.records],
            }
        if base_intent == AssistantIntent.SEARCH_DOCTORS and len(doctors) == 1:
            profile = _doctor_profile_reply(config, doctors[0]["full_name"], state)
            if profile is not None:
                entities["_flow"] = profile.pop("_flow")
                entities["_skip_llm_rewrite"] = True
                return {"extracted_entities": entities, **profile}
        if base_intent == AssistantIntent.SEARCH_DOCTORS:
            entries = []
            for doctor in doctors[:5]:
                speciality = doctor["specialisation"]
                if doctor["department_name"] and doctor["department_name"] != speciality:
                    speciality += f", {doctor['department_name']}"
                location = f" at {doctor['location']}" if doctor.get("location") else ""
                entries.append(f"{doctor['full_name']} ({speciality}){location}")
            summary = "; ".join(entries)
            return {
                "extracted_entities": entities,
                "final_response": (
                    f"Available doctors: {summary}. Shall I check {doctors[0]['full_name']}'s "
                    "open times, or would you like a different doctor?"
                ),
            }
        if len(doctors) == 1:
            entities["_doctor_id"] = doctors[0]["doctor_id"]
            entities["_doctor_name"] = doctors[0]["full_name"]
        return {"extracted_entities": entities}

    if tool_name == "check_available_slots":
        slots = data.get("slots") or []
        entities["_available_slots"] = slots
        if agent_intent == AgentIntent.RESCHEDULE_APPOINTMENT:
            return {"extracted_entities": entities}
        if not slots:
            return {
                "extracted_entities": entities,
                "final_response": (
                    f"No open appointment slots were found for {data.get('target_date')}. "
                    "Please try another date or department."
                ),
            }
        preview = "; ".join(
            f"{s['doctor_name']} at {_format_slot_label(s['scheduled_at'])}" for s in slots[:4]
        )
        return {
            "extracted_entities": entities,
            "final_response": f"Open slots for {data.get('target_date')}: {preview}.",
        }

    if tool_name == "get_patient_appointments":
        appts = data.get("appointments") or []
        if agent_intent in {
            AgentIntent.CANCEL_APPOINTMENT,
            AgentIntent.RESCHEDULE_APPOINTMENT,
            AgentIntent.CHECK_IN_VISIT,
        }:
            entities["_appointments"] = appts
            return {"extracted_entities": entities}
        active = [a for a in appts if a.get("status") in {"confirmed", "pending"}]
        if not active:
            return {
                "extracted_entities": entities,
                "final_response": "You currently have no upcoming confirmed appointments.",
            }
        return {
            "extracted_entities": entities,
            "final_response": _appointments_reply(active, ctx),
        }

    if tool_name == "cancel_appointment":
        if latest.get("success"):
            appt = data.get("appointment") or {}
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "final_response": (
                    "Done, your appointment"
                    + (
                        f" on {_format_when(str(appt['scheduled_at']))}"
                        if appt.get("scheduled_at")
                        else ""
                    )
                    + " is cancelled. Would you like to book another time?"
                ),
            }
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "final_response": latest.get("error") or "Could not cancel appointment.",
        }

    if tool_name == "reschedule_appointment":
        if latest.get("success"):
            appt = data.get("appointment") or {}
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "current_journey_stage": "APPOINTMENT",
                "final_response": (
                    f"Done, your appointment has been rescheduled to "
                    f"{_format_when(str(appt.get('scheduled_at') or ''))}."
                    + (appointment_directions(ctx.db, appt.get("doctor_id")) if ctx else "")
                    + " Is there anything else I can help you with?"
                ),
            }
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "final_response": latest.get("error") or "Could not reschedule appointment.",
        }

    if tool_name == "get_patient_journey":
        if not data.get("found"):
            return {
                "extracted_entities": entities,
                "final_response": "You do not have an active patient journey yet.",
            }
        return {
            "extracted_entities": entities,
            "final_response": (
                f"Your current journey stage is {data['current_stage']} (status: {data['status']})."
                + (
                    stage_directions(ctx.db, data["current_stage"])
                    if ctx and data["current_stage"] != "VISIT"
                    else ""
                )
            ),
        }

    if tool_name == "get_registration_status":
        if agent_intent in {AgentIntent.SUBMIT_REGISTRATION, AgentIntent.CHECK_IN_VISIT}:
            entities["_reg_status"] = data
            return {"extracted_entities": entities}
        return {
            "extracted_entities": entities,
            "final_response": (
                f"Your registration verification status is: {data.get('verification_status')}."
            ),
        }

    if tool_name == "submit_registration":
        if latest.get("success"):
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "final_response": (
                    f"Registration submitted (ID: {data.get('registration_id')}); "
                    "awaiting hospital staff verification."
                    + (
                        f" For in-person help, visit {place}."
                        if ctx and (place := destination(ctx.db, "A-002"))
                        else ""
                    )
                ),
            }
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "final_response": latest.get("error") or "Could not submit registration.",
        }

    if tool_name == "check_in_patient":
        if latest.get("success"):
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "current_journey_stage": "VISIT",
                "final_response": (
                    f"Checked in for your hospital visit (Visit ID: {data.get('visit_id')})."
                    + (appointment_directions(ctx.db, data.get("doctor_id")) if ctx else "")
                ),
            }
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "final_response": latest.get("error") or "Could not complete hospital check-in.",
        }

    if tool_name == "update_patient_profile":
        if latest.get("success"):
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "final_response": data.get("summary") or "Updated your patient profile.",
            }
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "final_response": latest.get("error") or "Could not update profile.",
        }

    if tool_name == "get_patient_notifications":
        items = data.get("notifications") or []
        if not items:
            return {
                "extracted_entities": entities,
                "final_response": "You have no notifications or reminders at this time.",
            }
        preview = "; ".join(
            f"[{n['notification_type']}] {n['message']} ({n['delivery_status']})" for n in items[:3]
        )
        return {
            "extracted_entities": entities,
            "final_response": f"You have {len(items)} notification(s): {preview}",
        }

    if tool_name == "get_queue_position":
        if not data.get("found"):
            return {
                "extracted_entities": entities,
                "final_response": (
                    "You do not have an active queue ticket yet. Once checked in at the "
                    "hospital, your live queue ticket and position appear under Visit & Queue "
                    "Status."
                ),
            }
        return {
            "extracted_entities": entities,
            "final_response": (
                f"Your queue ticket is {data['ticket_code']} (status: {data['queue_status']}). "
                f"Patients ahead of you: {data['position_ahead']}. "
                f"Estimated wait time: ~{data['estimated_wait_minutes']} minutes "
                f"({data['wait_time_disclaimer']})"
                + (appointment_directions(ctx.db, data.get("doctor_id")) if ctx else "")
            ),
        }

    if tool_name == "retrieve_approved_discharge_instructions":
        entities["_skip_llm_rewrite"] = True
        entities["_skip_translation"] = True
        if not data.get("found"):
            return {
                "extracted_entities": entities,
                "final_response": (
                    data.get("summary") or "No discharge record found for your latest visit."
                ),
            }
        notice = data.get("clinical_notice")
        status_val = data.get("approval_status", "draft")
        header = (
            f"Discharge Status: {status_val} "
            f"(clinically_approved={data.get('is_clinically_approved')}, "
            f"translation_approved={data.get('translation_approved')})."
        )
        parts = [header]
        if notice:
            parts.append(notice)
        if not data.get("is_clinically_approved"):
            parts.append(
                "Note: These instructions are still a clinical draft awaiting doctor/admin "
                "approval and cannot yet be relied upon as final discharge instructions."
            )
        else:
            parts.append(
                f"Instructions ({data.get('source_language', 'en')}): "
                f"{data.get('instructions_text', '')}"
            )
            q_lower = state["normalized_english_input"].lower()
            if any(
                w in q_lower for w in ("explain", "understand", "meaning", "simplify", "summary")
            ):
                parts.append(
                    "Guidance on your approved instructions: Please follow every instruction, "
                    "timing, and warning listed verbatim above without changing any dosages or "
                    "restrictions. If anything feels unclear or symptoms worsen, contact "
                    "hospital clinical staff directly."
                )
        return {"extracted_entities": entities, "final_response": "\n\n".join(parts)}

    if tool_name == "get_followup_schedule":
        follow_ups = data.get("follow_ups") or []
        if not follow_ups:
            return {
                "extracted_entities": entities,
                "final_response": "You have no follow-up visits scheduled at this time.",
            }
        latest_fu = follow_ups[0]
        notes_part = f" Notes: {latest_fu['notes']}." if latest_fu.get("notes") else ""
        return {
            "extracted_entities": entities,
            "final_response": (
                f"Your follow-up is scheduled for {latest_fu['scheduled_date']} "
                f"(status: {latest_fu['status']}).{notes_part}"
                + (stage_directions(ctx.db, "FOLLOW_UP") if ctx else "")
            ),
        }

    if tool_name == "search_hospital_faq":
        sufficient = bool(data.get("sufficient_evidence"))
        located = entities.pop("_navigation_reply", None)
        if not located and ctx is not None:
            located = location_reply(ctx.db, state["normalized_english_input"])
        if located:
            entities["_skip_llm_rewrite"] = True
            return {"extracted_entities": entities, "final_response": located}
        if not latest.get("success"):
            entities["_skip_llm_rewrite"] = True
            return {
                "extracted_entities": entities,
                "final_response": "I couldn't check hospital information. Please try again.",
            }
        if sufficient:
            citations = data.get("citations") or []
            snippets = citations[0]["snippet"].strip()
            entities["_skip_llm_rewrite"] = True
            return {
                "extracted_entities": entities,
                "final_response": f"{snippets} Is there anything else I can help you with?",
            }
        question = state["normalized_english_input"]
        if _is_real_llm(_cfg(config).get("llm_provider")):
            if suggest_topics(question, limit=1):
                return {"extracted_entities": entities}  # plan loads the whole topic next
        return _missing_info_reply(
            state, entities, general=agent_intent == AgentIntent.GENERAL_GUIDANCE
        )

    if tool_name == "get_hospital_knowledge":
        text = (data.get("text") or "") if data.get("found") else ""
        answered = _llm_answer(state, _cfg(config), entities, text) if text else None
        if answered is not None:
            return answered
        return _missing_info_reply(
            state, entities, general=agent_intent == AgentIntent.GENERAL_GUIDANCE
        )

    return {
        "extracted_entities": entities,
        "final_response": latest.get("summary") or "Completed requested operation.",
    }


# Doctor names, dates, times, IDs and confirmation wording must never be LLM-paraphrased.
_NO_REWRITE_INTENTS = frozenset(
    {
        # Tool-grounded operational answers: an LLM rewrite can drop or alter verified facts
        # (doctor lists, slot times, statuses), so the deterministic text is spoken as-is.
        AgentIntent.FIND_DOCTOR.value,
        AgentIntent.CHECK_APPOINTMENT_STATUS.value,
        AgentIntent.CHECK_QUEUE_POSITION.value,
        AgentIntent.BOOK_APPOINTMENT.value,
        AgentIntent.RESCHEDULE_APPOINTMENT.value,
        AgentIntent.CANCEL_APPOINTMENT.value,
        AgentIntent.SUBMIT_REGISTRATION.value,
        AgentIntent.CHECK_IN_VISIT.value,
        AgentIntent.UPDATE_PROFILE.value,
        # Care coordination: results, bills, messages, consults and triage read facts verbatim.
        *(i.value for i in care_flows.CARE_INTENTS),
        AgentIntent.REGISTER_PATIENT.value,
    }
)


def respond_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Generate final concise response while respecting safety and translation boundaries."""
    cfg = _cfg(config)
    llm_provider: LLMProvider | None = cfg.get("llm_provider")
    history: list[LLMMessage] = cfg.get("history", [])
    context_summary: dict[str, Any] = cfg.get("context_summary", {})
    entities = state.get("extracted_entities") or {}

    draft_reply = state.get("final_response") or (
        "I am ready to help with your hospital journey. How may I assist you?"
    )
    if (
        llm_provider is not None
        and not isinstance(llm_provider, MockLLMProvider)
        and not state.get("safety_flagged")
        and not entities.get("_skip_llm_rewrite")
        and state.get("current_intent") not in _NO_REWRITE_INTENTS
    ):
        try:
            rewritten = llm_provider.generate_response(
                system_prompt=build_system_prompt(context_summary),
                history=history,
                user_message=state["user_input"],
                language=state["conversation_language"],
                context_summary=context_summary,
                tool_results=state["tool_results"],
                draft_reply=draft_reply,
            )
            if rewritten and rewritten.strip():
                draft_reply = rewritten.strip()
        except ExternalServiceError:
            pass

    if entities.get("_read_summary"):
        draft_reply = f"{entities['_read_summary']}\n\nBooking\n{draft_reply}"
    return {"final_response": draft_reply}


def route_after_understand(state: AgentState) -> str:
    if state.get("safety_flagged"):
        return "respond"
    return "plan"


def route_after_plan(state: AgentState) -> str:
    entities = state.get("extracted_entities") or {}
    if entities.get("_next_tool_call"):
        return "execute_tool"
    return "respond"


def route_after_observe(state: AgentState) -> str:
    if state.get("final_response"):
        return "respond"
    if state["step_count"] >= state["max_steps"]:
        return "respond"
    return "plan"


def _create_state_graph() -> StateGraph:
    graph = StateGraph(AgentState)
    graph.add_node("understand", understand_node)
    graph.add_node("plan", plan_node)
    graph.add_node("execute_tool", execute_tool_node)
    graph.add_node("observe", observe_node)
    graph.add_node("respond", respond_node)

    graph.add_edge(START, "understand")
    graph.add_conditional_edges(
        "understand",
        route_after_understand,
        {"respond": "respond", "plan": "plan"},
    )
    graph.add_conditional_edges(
        "plan",
        route_after_plan,
        {"execute_tool": "execute_tool", "respond": "respond"},
    )
    graph.add_edge("execute_tool", "observe")
    graph.add_conditional_edges(
        "observe",
        route_after_observe,
        {"plan": "plan", "respond": "respond"},
    )
    graph.add_edge("respond", END)
    return graph


def compile_patient_agent_graph(checkpointer: BaseCheckpointSaver | None = None):
    """Compile the stateful LangGraph workflow with an optional persistent checkpointer."""
    return _create_state_graph().compile(checkpointer=checkpointer)


@lru_cache(maxsize=1)
def build_patient_agent_graph():
    """Compile and cache the stateless LangGraph workflow for patient turns."""
    return compile_patient_agent_graph(checkpointer=None)
