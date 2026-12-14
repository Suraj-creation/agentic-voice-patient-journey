import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agent.entities import resolve_booking_entities
from app.agent.intent import AgentIntent, detect_agent_intent
from app.agent.planner import AgentPlanner
from app.agent.policies import ActionRiskTier, ToolPermissionPolicy
from app.agent.state import AgentState
from app.agent.tool_registry import AgentToolRegistry, ToolExecutionContext
from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.guardrails import (
    SYSTEM_PROMPT,
    check_medical_safety_route,
    get_insufficient_rag_message,
)
from app.modules.ai_assistant.intent import AssistantIntent, detect_intent_deterministic
from app.modules.ai_assistant.providers.base import LLMMessage, LLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.journeys.models import JourneyStatus

_ASSISTANT_TO_AGENT_INTENT: dict[AssistantIntent, AgentIntent] = {
    AssistantIntent.SEARCH_DOCTORS: AgentIntent.FIND_DOCTOR,
    AssistantIntent.CHECK_AVAILABILITY: AgentIntent.FIND_DOCTOR,
    AssistantIntent.BOOK_APPOINTMENT: AgentIntent.BOOK_APPOINTMENT,
    AssistantIntent.CHECK_APPOINTMENT: AgentIntent.CHECK_APPOINTMENT_STATUS,
    AssistantIntent.CHECK_JOURNEY_STATUS: AgentIntent.GENERAL_GUIDANCE,
    AssistantIntent.CHECK_REGISTRATION_STATUS: AgentIntent.COMPLETE_REGISTRATION,
    AssistantIntent.CHECK_QUEUE_STATUS: AgentIntent.CHECK_QUEUE_POSITION,
    AssistantIntent.DISCHARGE_INSTRUCTIONS: AgentIntent.EXPLAIN_DISCHARGE,
    AssistantIntent.CHECK_FOLLOW_UP: AgentIntent.SCHEDULE_FOLLOWUP,
    AssistantIntent.HOSPITAL_FAQ: AgentIntent.RETRIEVE_HOSPITAL_INFO,
    AssistantIntent.MEDICAL_CONCERN: AgentIntent.MEDICAL_CONCERN,
    AssistantIntent.GENERAL_GUIDANCE: AgentIntent.GENERAL_GUIDANCE,
}

_AGENT_TO_ASSISTANT_INTENT: dict[AgentIntent, AssistantIntent] = {
    AgentIntent.FIND_DOCTOR: AssistantIntent.SEARCH_DOCTORS,
    AgentIntent.BOOK_APPOINTMENT: AssistantIntent.BOOK_APPOINTMENT,
    AgentIntent.RESCHEDULE_APPOINTMENT: AssistantIntent.BOOK_APPOINTMENT,
    AgentIntent.CANCEL_APPOINTMENT: AssistantIntent.BOOK_APPOINTMENT,
    AgentIntent.CHECK_APPOINTMENT_STATUS: AssistantIntent.CHECK_APPOINTMENT,
    AgentIntent.COMPLETE_REGISTRATION: AssistantIntent.CHECK_REGISTRATION_STATUS,
    AgentIntent.CHECK_QUEUE_POSITION: AssistantIntent.CHECK_QUEUE_STATUS,
    AgentIntent.RETRIEVE_HOSPITAL_INFO: AssistantIntent.HOSPITAL_FAQ,
    AgentIntent.EXPLAIN_DISCHARGE: AssistantIntent.DISCHARGE_INSTRUCTIONS,
    AgentIntent.SCHEDULE_FOLLOWUP: AssistantIntent.CHECK_FOLLOW_UP,
    AgentIntent.MEDICAL_CONCERN: AssistantIntent.MEDICAL_CONCERN,
    AgentIntent.GENERAL_GUIDANCE: AssistantIntent.GENERAL_GUIDANCE,
}


def _cfg(config: RunnableConfig) -> dict[str, Any]:
    return config.get("configurable", {})


def _format_slot_label(iso_str: str) -> str:
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M")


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

    if preferred_time:
        tz = ZoneInfo(timezone_name)
        for slot in slots:
            dt = datetime.fromisoformat(slot["scheduled_at"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt.astimezone(timezone.utc).strftime("%H:%M") == preferred_time:
                return slot, []
        for slot in slots:
            dt = datetime.fromisoformat(slot["scheduled_at"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt.astimezone(tz).strftime("%H:%M") == preferred_time:
                return slot, []
        return None, slots

    if time_window and len(time_window) == 2:
        start_hhmm, end_hhmm = time_window[0], time_window[1]
        in_window: list[dict[str, Any]] = []
        for slot in slots:
            dt = datetime.fromisoformat(slot["scheduled_at"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            hhmm = dt.astimezone(timezone.utc).strftime("%H:%M")
            if start_hhmm <= hhmm < end_hhmm:
                in_window.append(slot)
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
) -> bool:
    """Detect whether the patient changed doctor, date, or time on an active draft."""
    if slot_index is not None:
        return True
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
        pending_dt = datetime.fromisoformat(pending_dt_raw)
        if pending_dt.tzinfo is None:
            pending_dt = pending_dt.replace(tzinfo=timezone.utc)
        if preferred_date and pending_dt.date().isoformat() != preferred_date:
            return True
        if preferred_time and pending_dt.strftime("%H:%M") != preferred_time:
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


def understand_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Classify patient intent, resolve Asia/Kolkata entities, and evaluate pending state."""
    cfg = _cfg(config)
    llm_provider: LLMProvider | None = cfg.get("llm_provider")
    history: list[LLMMessage] = cfg.get("history", [])
    context_summary: dict[str, Any] = cfg.get("context_summary", {})
    timezone_name: str = cfg.get("timezone_name", "Asia/Kolkata")
    reference_now: datetime | None = cfg.get("reference_now")
    speech_confidence: float | None = cfg.get("speech_confidence")

    raw_text = state["user_input"]
    english_text = state["normalized_english_input"]
    lang = state["conversation_language"]

    resolved_en = resolve_booking_entities(
        english_text, timezone_name=timezone_name, reference_now=reference_now
    )
    resolved_raw = resolve_booking_entities(
        raw_text, timezone_name=timezone_name, reference_now=reference_now
    )

    entities: dict[str, Any] = dict(state.get("extracted_entities") or {})
    doctor_name = resolved_en.doctor_name or resolved_raw.doctor_name
    department = (
        resolved_en.department_or_specialisation
        or resolved_raw.department_or_specialisation
    )
    pref_date = resolved_en.preferred_date or resolved_raw.preferred_date
    pref_time = resolved_en.preferred_time or resolved_raw.preferred_time
    time_window = resolved_en.time_window or resolved_raw.time_window
    slot_index = resolved_en.slot_index or resolved_raw.slot_index

    base_intent = detect_intent_deterministic(english_text)
    agent_intent = detect_agent_intent(english_text)
    if llm_provider is not None and not isinstance(llm_provider, MockLLMProvider):
        try:
            analysis = llm_provider.analyze_turn(
                system_prompt=SYSTEM_PROMPT,
                history=history,
                user_message=english_text,
                context_summary=context_summary,
            )
            base_intent = analysis.intent
            agent_intent = _ASSISTANT_TO_AGENT_INTENT.get(base_intent, agent_intent)
            if analysis.entities.doctor_name and not doctor_name:
                doctor_name = analysis.entities.doctor_name
            if analysis.entities.department_or_specialisation and not department:
                department = analysis.entities.department_or_specialisation
            if analysis.entities.preferred_date and not pref_date:
                pref_date = analysis.entities.preferred_date
            if analysis.entities.preferred_time and not pref_time:
                pref_time = analysis.entities.preferred_time
        except ExternalServiceError:
            base_intent = detect_intent_deterministic(english_text)
            agent_intent = detect_agent_intent(english_text)

    # Carry forward active multi-turn booking answers (Scenario C / Scenario B).
    prior_booking_active = bool(entities.get("_prior_booking_active"))
    has_booking_slots = any(
        [doctor_name, department, pref_date, pref_time, time_window, slot_index]
    )
    faq_markers = (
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
    looks_like_faq = "?" in english_text or any(m in english_text.lower() for m in faq_markers)
    if (
        prior_booking_active
        and has_booking_slots
        and not looks_like_faq
        and base_intent
        in {
            AssistantIntent.GENERAL_GUIDANCE,
            AssistantIntent.CHECK_AVAILABILITY,
            AssistantIntent.HOSPITAL_FAQ,
        }
    ):
        agent_intent = AgentIntent.BOOK_APPOINTMENT
        base_intent = AssistantIntent.BOOK_APPOINTMENT

    entities["_assistant_intent"] = base_intent.value

    if base_intent == AssistantIntent.MEDICAL_CONCERN:
        safety_reply = check_medical_safety_route(
            AssistantIntent.MEDICAL_CONCERN, lang
        )
        return {
            "current_intent": AgentIntent.MEDICAL_CONCERN.value,
            "current_task": "Medical safety escalation",
            "safety_flagged": True,
            "final_response": safety_reply,
            "extracted_entities": entities,
        }

    # Apply newly extracted entities cleanly over any carried-over draft fields.
    if doctor_name:
        if entities.get("doctor_name") and entities["doctor_name"].lower() != doctor_name.lower():
            for stale_key in (
                "_doctor_id",
                "_doctor_name",
                "_searched_doctors",
                "_available_slots",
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
            ):
                entities.pop(stale_key, None)
        entities["department_or_specialisation"] = department
    if pref_date:
        new_date_iso = pref_date.isoformat()
        if entities.get("preferred_date") != new_date_iso:
            entities.pop("_available_slots", None)
        entities["preferred_date"] = new_date_iso
    if pref_time:
        entities["preferred_time"] = pref_time
        entities.pop("time_window", None)
    elif time_window:
        entities["time_window"] = list(time_window)
        entities.pop("preferred_time", None)
    if slot_index is not None:
        entities["slot_index"] = slot_index

    pending_action = state.get("pending_action")
    approval_status = state.get("approval_status", "none")

    if pending_action is not None:
        p_type = str(pending_action.get("action_type") or "BOOK_APPOINTMENT")
        if p_type == "BOOK_APPOINTMENT" and _did_booking_change(
            pending_action,
            doctor_name=doctor_name,
            department=department,
            preferred_date=pref_date.isoformat() if pref_date else None,
            preferred_time=pref_time,
            slot_index=slot_index,
        ):
            if doctor_name is None and pending_action.get("doctor_id") and not department:
                entities["_doctor_id"] = str(pending_action["doctor_id"])
                entities["_doctor_name"] = pending_action.get("doctor_name")
            if pref_date is None and isinstance(pending_action.get("scheduled_at_utc"), str):
                entities["preferred_date"] = (
                    datetime.fromisoformat(pending_action["scheduled_at_utc"]).date().isoformat()
                )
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
            elif base_intent in {
                AssistantIntent.GENERAL_GUIDANCE,
                AssistantIntent.BOOK_APPOINTMENT,
                AssistantIntent.HOSPITAL_FAQ,
            } and not any(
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
    state: AgentState, context_summary: dict[str, Any], timezone_name: str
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
            "final_response": (
                "Please reply 'Yes, book it' to confirm the pending appointment with "
                f"{pending.get('doctor_name', 'the doctor')}, or 'No, cancel' to decline."
            ),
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
            return {
                "needs_clarification": True,
                "final_response": "Which doctor or department would you like to consult?",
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
    if not pref_date:
        doc_label = entities.get("_doctor_name") or "this doctor"
        return {
            "needs_clarification": True,
            "final_response": (
                f"What date and time would you prefer for your visit with {doc_label}?"
            ),
        }

    slots = entities.get("_available_slots")
    if slots is None:
        return {
            "tool": {
                "name": "check_available_slots",
                "args": {
                    "target_date": pref_date,
                    "doctor_id": doc_id,
                },
            }
        }

    if not slots:
        doc_label = entities.get("_doctor_name") or "this doctor"
        return {
            "final_response": (
                f"No appointment slots are available on {pref_date} for {doc_label}. "
                "Please pick another date."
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
        doc_label = entities.get("_doctor_name") or slots[0]["doctor_name"]
        alt_labels = ", ".join(_format_slot_label(s["scheduled_at"]) for s in alternatives[:5])
        if entities.get("preferred_time"):
            return {
                "needs_clarification": True,
                "final_response": (
                    f"Unfortunately, {doc_label} is unavailable at {entities['preferred_time']} "
                    f"on {pref_date}. Available slots are: {alt_labels}. Which would you prefer?"
                ),
            }
        return {
            "needs_clarification": True,
            "final_response": (
                f"Available slots for {doc_label} on {pref_date} are: {alt_labels}. "
                "Which time would you prefer?"
            ),
        }

    return {
        "tool": {
            "name": "create_pending_booking",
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
                f"Your appointment on {target_appt['scheduled_at']} is scheduled. "
                "Please confirm below or reply 'Confirm cancellation' if you want me to cancel it."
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
            f"{chosen_slot['doctor_name']} is available at {chosen_slot['scheduled_at']}. "
            "Please confirm below or reply 'Confirm reschedule' to move your appointment."
        ),
    }


def _plan_journey_action_step(
    state: AgentState, intent: AgentIntent
) -> dict[str, Any]:
    entities = dict(state.get("extracted_entities") or {})
    if intent == AgentIntent.SUBMIT_REGISTRATION:
        reg_status = entities.get("_reg_status")
        if reg_status is None:
            return {"tool": {"name": "get_registration_status", "args": {}}}
        if reg_status.get("verification_status") == "verified":
            return {"final_response": "Your hospital registration is already verified."}
        submitted_info: dict[str, Any] = {
            "submitted_via": "ai_agent",
            "consent_accepted": True,
        }
        id_m = re.search(
            r"\b(?:id|passport|aadhaar)\s*[:#]?\s*([A-Za-z0-9\-]+)",
            state["user_input"],
            re.IGNORECASE,
        )
        if id_m:
            submitted_info["id_reference"] = id_m.group(1)
        return {
            "stage_pending": {
                "action_type": "SUBMIT_REGISTRATION",
                "payload": {
                    "journey_id": state.get("journey_id"),
                    "submitted_info": submitted_info,
                },
            },
            "final_response": (
                "I have prepared your registration submission. "
                "Please confirm below or reply 'Confirm' to submit it for "
                "staff verification."
            ),
        }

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
                f"I prepared profile update ({preview}). Please confirm below or reply "
                "'Confirm' to apply this change."
            ),
        }

    return {}


def plan_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Select the next bounded tool invocation or return the drafted answer."""
    cfg = _cfg(config)
    context_summary: dict[str, Any] = cfg.get("context_summary", {})
    timezone_name: str = cfg.get("timezone_name", "Asia/Kolkata")
    llm_provider: LLMProvider | None = cfg.get("llm_provider")
    registry: AgentToolRegistry = cfg["registry"]
    ctx: ToolExecutionContext = cfg["ctx"]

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
    agent_intent = AgentIntent(
        state.get("current_intent") or AgentIntent.GENERAL_GUIDANCE.value
    )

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
            "final_response": (
                "Please reply 'Yes, book it' to confirm the pending action, "
                "or 'No, cancel' to decline."
            ),
        }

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

    if agent_intent in {
        AgentIntent.SUBMIT_REGISTRATION,
        AgentIntent.CHECK_IN_VISIT,
        AgentIntent.UPDATE_PROFILE,
    }:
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

    if agent_intent == AgentIntent.BOOK_APPOINTMENT:
        booking_plan = _plan_booking_step(state, context_summary, timezone_name)
        if "tool" in booking_plan:
            tool_call = booking_plan["tool"]
            if not AgentPlanner.is_duplicate_tool_call(
                executed_tools=state["executed_tools"],
                tool_name=tool_call["name"],
                arguments=tool_call["args"],
            ):
                entities["_next_tool_call"] = tool_call
                return {"extracted_entities": entities}
        if "final_response" in booking_plan:
            return {
                "extracted_entities": entities,
                "needs_clarification": bool(booking_plan.get("needs_clarification", False)),
                "final_response": booking_plan["final_response"],
            }

    if (
        llm_provider is not None
        and not isinstance(llm_provider, MockLLMProvider)
        and state["step_count"] == 0
        and base_intent == AssistantIntent.GENERAL_GUIDANCE
    ):
        allowed_schemas = [
            t.to_openai_tool()
            for t in registry.list_tools(role=ctx.actor.role)
            if t.risk_tier == ActionRiskTier.READ_LOW_RISK
        ]
        try:
            decision = llm_provider.plan_next_step(
                system_prompt=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": state["normalized_english_input"]}],
                tools=allowed_schemas,
                timezone_name=timezone_name,
            )
            if decision.tool_calls:
                first_call = decision.tool_calls[0]
                if (
                    registry.has_tool(first_call.name)
                    and registry.get(first_call.name).risk_tier == ActionRiskTier.READ_LOW_RISK
                    and not AgentPlanner.is_duplicate_tool_call(
                        executed_tools=state["executed_tools"],
                        tool_name=first_call.name,
                        arguments=first_call.arguments,
                    )
                ):
                    entities["_next_tool_call"] = {
                        "name": first_call.name,
                        "args": first_call.arguments,
                    }
                    return {"extracted_entities": entities}
        except ExternalServiceError:
            pass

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

    if base_intent == AssistantIntent.HOSPITAL_FAQ and not state["executed_tools"]:
        entities["_next_tool_call"] = {
            "name": "search_hospital_faq",
            "args": {"query": state["normalized_english_input"]},
        }
        return {"extracted_entities": entities}

    stage = context_summary.get("current_stage") or "not started"
    return {
        "extracted_entities": entities,
        "final_response": (
            "I can help you search doctors, check availability, propose an appointment booking, "
            f"look up hospital policies, or check queue and follow-ups. Current stage: {stage}."
        ),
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
    state: AgentState, latest: dict[str, Any], entities: dict[str, Any]
) -> dict[str, Any]:
    tool_name = latest["tool"]
    data = latest.get("result") or {}

    if tool_name == "search_doctors":
        doctors = data.get("doctors") or []
        entities["_searched_doctors"] = doctors
        if not doctors:
            return {
                "extracted_entities": entities,
                "final_response": (
                    "I could not find an active doctor matching that specialty/name. "
                    "Please specify a department (e.g., Cardiology) or view the Doctor Directory."
                ),
            }
        if len(doctors) > 1:
            names = ", ".join(
                f"{d['full_name']} ({d['specialisation']})" for d in doctors[:5]
            )
            return {
                "extracted_entities": entities,
                "needs_clarification": True,
                "final_response": (
                    f"Multiple doctors matched your request: {names}. "
                    "Which doctor would you like to consult?"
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
            if not slots:
                return {
                    "extracted_entities": entities,
                    "final_response": (
                        f"{state.get('last_error') or 'That slot is no longer available.'} "
                        "No other slots are available on that date. Please pick another day."
                    ),
                }
            alt_labels = ", ".join(_format_slot_label(s["scheduled_at"]) for s in slots[:5])
            return {
                "extracted_entities": entities,
                "needs_clarification": True,
                "final_response": (
                    f"{state.get('last_error') or 'That slot is no longer available.'} "
                    f"Available alternative slots are: {alt_labels}. Which would you prefer?"
                ),
            }
        return {"extracted_entities": entities}

    if tool_name == "create_pending_booking":
        if not data.get("slot_available"):
            alts = data.get("alternative_slots") or []
            alt_labels = ", ".join(_format_slot_label(s["scheduled_at"]) for s in alts[:5])
            msg = (
                f"Unfortunately, that slot is unavailable. Available slots are: {alt_labels}. "
                "Which would you prefer?"
                if alts
                else "No appointment slots are available for the requested date."
            )
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "needs_clarification": bool(alts),
                "final_response": msg,
            }
        draft = data.get("pending_action") or {}
        doc_name = draft.get("doctor_name") or "the selected doctor"
        sched = draft.get("scheduled_at_utc") or ""
        return {
            "extracted_entities": entities,
            "pending_action": draft,
            "approval_status": "awaiting_confirmation",
            "final_response": (
                f"{doc_name} is available at {sched}. "
                "Please confirm below or reply 'Yes, book it' if you would like me to "
                "confirm this appointment."
            ),
        }

    if tool_name == "confirm_appointment_booking":
        if latest.get("success"):
            appt = data.get("appointment") or {}
            already = bool(data.get("already_confirmed"))
            sched = appt.get("scheduled_at", "")
            prefix = (
                "Your appointment was already confirmed"
                if already
                else "Your appointment has been confirmed"
            )
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "current_journey_stage": "APPOINTMENT",
                "final_response": f"{prefix} for {sched} (status: {appt.get('status')}).",
            }
        entities.pop("_available_slots", None)
        pending = state.get("pending_action") or {}
        if pending.get("doctor_id"):
            entities["_doctor_id"] = str(pending["doctor_id"])
            entities["_doctor_name"] = pending.get("doctor_name")
        if isinstance(pending.get("scheduled_at_utc"), str):
            entities["preferred_date"] = (
                datetime.fromisoformat(pending["scheduled_at_utc"]).date().isoformat()
            )
        return {
            "extracted_entities": entities,
            "pending_action": None,
            "approval_status": "failed",
            "last_error": latest.get("error") or "The requested slot is no longer available.",
        }

    return {"extracted_entities": entities}


def observe_node(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Observe the most recent tool output and either finish or continue planning."""
    if not state["tool_results"]:
        return {}

    latest = state["tool_results"][-1]
    tool_name = latest["tool"]
    data = latest.get("result") or {}
    entities = dict(state.get("extracted_entities") or {})
    agent_intent = AgentIntent(
        state.get("current_intent") or AgentIntent.GENERAL_GUIDANCE.value
    )
    base_intent = AssistantIntent(
        entities.get("_assistant_intent") or AssistantIntent.GENERAL_GUIDANCE.value
    )

    if agent_intent == AgentIntent.BOOK_APPOINTMENT:
        return _observe_booking_tool(state, latest, entities)

    if tool_name == "search_doctors":
        doctors = data.get("doctors") or []
        entities["_searched_doctors"] = doctors
        if not doctors:
            return {
                "extracted_entities": entities,
                "final_response": "No active doctors matched your search criteria.",
            }
        if base_intent == AssistantIntent.SEARCH_DOCTORS:
            summary = "; ".join(
                f"{d['full_name']} ({d['specialisation']}, {d['department_name']})"
                for d in doctors[:5]
            )
            return {
                "extracted_entities": entities,
                "final_response": f"Available doctors: {summary}.",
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
            f"{s['doctor_name']} at {s['scheduled_at']}" for s in slots[:4]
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
            "final_response": (
                f"Your next appointment is scheduled for {active[0]['scheduled_at']} "
                f"(status: {active[0]['status']})."
            ),
        }

    if tool_name == "cancel_appointment":
        if latest.get("success"):
            appt = data.get("appointment") or {}
            return {
                "extracted_entities": entities,
                "pending_action": None,
                "approval_status": "executed",
                "final_response": f"Appointment {appt.get('appointment_id')} has been cancelled.",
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
                    f"Your appointment has been rescheduled to {appt.get('scheduled_at')}."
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
                f"Your current journey stage is {data['current_stage']} "
                f"(status: {data['status']})."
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
            f"[{n['notification_type']}] {n['message']} ({n['delivery_status']})"
            for n in items[:3]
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
                w in q_lower
                for w in ("explain", "understand", "meaning", "simplify", "summary")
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
            ),
        }

    if tool_name == "search_hospital_faq":
        sufficient = bool(data.get("sufficient_evidence"))
        entities["_skip_llm_rewrite"] = not sufficient
        entities["_skip_translation"] = not sufficient
        if not sufficient:
            return {
                "extracted_entities": entities,
                "final_response": get_insufficient_rag_message(state["conversation_language"]),
            }
        citations = data.get("citations") or []
        snippets = "\n".join(f"- {c['snippet']}" for c in citations[:2])
        titles = ", ".join(dict.fromkeys(c["title"] for c in citations))
        return {
            "extracted_entities": entities,
            "final_response": (
                f"Based on verified hospital information:\n{snippets}\n\nSources: {titles}"
            ),
        }

    return {
        "extracted_entities": entities,
        "final_response": latest.get("summary") or "Completed requested operation.",
    }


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
    ):
        try:
            rewritten = llm_provider.generate_response(
                system_prompt=SYSTEM_PROMPT,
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
