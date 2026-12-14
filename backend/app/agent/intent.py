import enum

from app.modules.ai_assistant.intent import AssistantIntent, detect_intent_deterministic


class AgentIntent(str, enum.Enum):
    """Canonical patient journey goals recognized by the LangGraph agent."""

    FIND_DOCTOR = "find_doctor"
    BOOK_APPOINTMENT = "book_appointment"
    RESCHEDULE_APPOINTMENT = "reschedule_appointment"
    CANCEL_APPOINTMENT = "cancel_appointment"
    CHECK_APPOINTMENT_STATUS = "check_appointment_status"
    COMPLETE_REGISTRATION = "complete_registration"
    SUBMIT_REGISTRATION = "submit_registration"
    CHECK_IN_VISIT = "check_in_visit"
    CHECK_QUEUE_POSITION = "check_queue_position"
    RETRIEVE_HOSPITAL_INFO = "retrieve_hospital_info"
    EXPLAIN_DISCHARGE = "explain_discharge"
    SCHEDULE_FOLLOWUP = "schedule_followup"
    UPDATE_PROFILE = "update_profile"
    CHECK_NOTIFICATIONS = "check_notifications"
    MEDICAL_CONCERN = "medical_concern"
    GENERAL_GUIDANCE = "general_guidance"


_ASSISTANT_TO_AGENT_MAP: dict[AssistantIntent, AgentIntent] = {
    AssistantIntent.SEARCH_DOCTORS: AgentIntent.FIND_DOCTOR,
    AssistantIntent.BOOK_APPOINTMENT: AgentIntent.BOOK_APPOINTMENT,
    AssistantIntent.CHECK_AVAILABILITY: AgentIntent.BOOK_APPOINTMENT,
    AssistantIntent.CHECK_APPOINTMENT: AgentIntent.CHECK_APPOINTMENT_STATUS,
    AssistantIntent.CHECK_REGISTRATION_STATUS: AgentIntent.COMPLETE_REGISTRATION,
    AssistantIntent.CHECK_QUEUE_STATUS: AgentIntent.CHECK_QUEUE_POSITION,
    AssistantIntent.HOSPITAL_FAQ: AgentIntent.RETRIEVE_HOSPITAL_INFO,
    AssistantIntent.DISCHARGE_INSTRUCTIONS: AgentIntent.EXPLAIN_DISCHARGE,
    AssistantIntent.CHECK_FOLLOW_UP: AgentIntent.SCHEDULE_FOLLOWUP,
    AssistantIntent.MEDICAL_CONCERN: AgentIntent.MEDICAL_CONCERN,
    AssistantIntent.GENERAL_GUIDANCE: AgentIntent.GENERAL_GUIDANCE,
}


def detect_agent_intent(text: str) -> AgentIntent:
    """Detect granular agent intent with support for rescheduling and cancellation."""
    lower = text.lower()
    base = detect_intent_deterministic(text)
    if base == AssistantIntent.MEDICAL_CONCERN:
        return AgentIntent.MEDICAL_CONCERN

    if any(
        k in lower
        for k in (
            "reschedule",
            "move my appointment",
            "change appointment",
            "reagendar",
            "बदल",
            "ಮುಂದೂಡ",
            "পুনঃনির্ধারণ",
        )
    ):
        return AgentIntent.RESCHEDULE_APPOINTMENT

    if any(
        k in lower
        for k in (
            "cancel my appointment",
            "cancel appointment",
            "cancel booking",
            "रद्द",
            "ರದ್ದು",
            "বাতিল",
        )
    ):
        return AgentIntent.CANCEL_APPOINTMENT

    if any(
        k in lower
        for k in (
            "check me in",
            "check in for",
            "hospital check-in",
            "hospital check in",
            "i have arrived",
        )
    ):
        return AgentIntent.CHECK_IN_VISIT

    if (
        ("submit" in lower and "registration" in lower)
        or ("complete" in lower and "registration" in lower)
        or "pre-register" in lower
        or "register me" in lower
    ):
        return AgentIntent.SUBMIT_REGISTRATION

    if "update" in lower and any(
        field in lower for field in ("phone", "language", "address", "profile")
    ) or any(
        k in lower
        for k in (
            "change my phone",
            "change my preferred language",
        )
    ):
        return AgentIntent.UPDATE_PROFILE

    if (
        "notification" in lower
        or "my reminders" in lower
        or "any reminders" in lower
        or "show reminders" in lower
    ):
        return AgentIntent.CHECK_NOTIFICATIONS

    return _ASSISTANT_TO_AGENT_MAP.get(base, AgentIntent.GENERAL_GUIDANCE)
