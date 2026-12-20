# ruff: noqa: E501
import enum
import re

from app.agent.triage import has_red_flag, has_symptom_cue
from app.modules.ai_assistant.intent import AssistantIntent, detect_intent_deterministic


class AgentIntent(str, enum.Enum):
    """Canonical patient goals. The classifier returns these values directly."""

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
    REGISTER_PATIENT = "register_patient"
    REQUEST_CONSULTATION = "request_consultation"
    SYMPTOM_TRIAGE = "symptom_triage"
    CAPABILITIES = "capabilities"
    SMALL_TALK = "small_talk"
    MESSAGE_CARE_TEAM = "message_care_team"
    READ_CARE_MESSAGES = "read_care_messages"
    REPLY_CARE_MESSAGE = "reply_care_message"
    CHECK_LAB_RESULTS = "check_lab_results"
    CHECK_PRESCRIPTIONS = "check_prescriptions"
    REQUEST_REFILL = "request_refill"
    CHECK_BILLS = "check_bills"
    BILLING_QUERY = "billing_query"


# One line per intent, shown to the LLM classifier.
INTENT_DESCRIPTIONS: dict[AgentIntent, str] = {
    AgentIntent.FIND_DOCTOR: "list or search doctors / specialists by name or department",
    AgentIntent.BOOK_APPOINTMENT: "book an in-person appointment, check open slots",
    AgentIntent.RESCHEDULE_APPOINTMENT: "move an existing appointment to another time",
    AgentIntent.CANCEL_APPOINTMENT: "cancel an existing appointment",
    AgentIntent.CHECK_APPOINTMENT_STATUS: "ask about the patient's own upcoming appointments",
    AgentIntent.COMPLETE_REGISTRATION: "ask about the status of the patient's registration",
    AgentIntent.SUBMIT_REGISTRATION: "submit the hospital pre-registration (same as register_patient)",
    AgentIntent.CHECK_IN_VISIT: "check in on arrival for a visit",
    AgentIntent.CHECK_QUEUE_POSITION: "ask about queue ticket, position or wait time",
    AgentIntent.RETRIEVE_HOSPITAL_INFO: (
        "factual hospital question: visiting hours, parking, locations, insurance policy, documents"
    ),
    AgentIntent.EXPLAIN_DISCHARGE: "read or explain the approved discharge instructions",
    AgentIntent.SCHEDULE_FOLLOWUP: "ask about a follow-up visit",
    AgentIntent.UPDATE_PROFILE: "change phone, address, language or name on the profile",
    AgentIntent.CHECK_NOTIFICATIONS: "read notifications and reminders",
    AgentIntent.MEDICAL_CONCERN: "asks for a diagnosis, medicine, dose or interpretation (must refuse)",
    AgentIntent.GENERAL_GUIDANCE: "anything else, a general question or unclear request",
    AgentIntent.REGISTER_PATIENT: "wants to register / pre-register at the hospital",
    AgentIntent.REQUEST_CONSULTATION: (
        "wants to talk to a doctor by video or phone, or a callback"
    ),
    AgentIntent.SYMPTOM_TRIAGE: "describes a symptom or health problem and needs the right doctor",
    AgentIntent.CAPABILITIES: "asks what the assistant can do or how it can help",
    AgentIntent.SMALL_TALK: (
        "greeting, thanks, filler or an unfinished fragment (umm, wait, I have...)"
    ),
    AgentIntent.MESSAGE_CARE_TEAM: (
        "wants to send a message or question to a nurse, pharmacy, lab, billing, front desk or doctor"
    ),
    AgentIntent.READ_CARE_MESSAGES: "asks for new messages or replies from the care team",
    AgentIntent.REPLY_CARE_MESSAGE: "wants to reply to a message from the care team",
    AgentIntent.CHECK_LAB_RESULTS: "asks for their test / lab results or reports",
    AgentIntent.CHECK_PRESCRIPTIONS: "asks about their prescriptions or medicines on file",
    AgentIntent.REQUEST_REFILL: "asks for a prescription refill",
    AgentIntent.CHECK_BILLS: "asks about their bills, invoices, amount due or how to pay",
    AgentIntent.BILLING_QUERY: "has a question or dispute about a specific bill or charge",
}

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

# Stored/legacy view of an agent intent (keeps persisted values and old clients stable).
_AGENT_TO_ASSISTANT_MAP: dict[AgentIntent, AssistantIntent] = {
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


def legacy_assistant_intent(intent: AgentIntent, text: str = "") -> AssistantIntent:
    """Legacy AssistantIntent used by the booking sub-planner; new intents map to guidance."""
    if intent == AgentIntent.FIND_DOCTOR and text:
        if detect_intent_deterministic(text) == AssistantIntent.CHECK_AVAILABILITY:
            return AssistantIntent.CHECK_AVAILABILITY
    return _AGENT_TO_ASSISTANT_MAP.get(intent, AssistantIntent.GENERAL_GUIDANCE)


def parse_agent_intent(value: object) -> AgentIntent | None:
    """Validate a classifier-returned intent string against the enum."""
    if isinstance(value, AgentIntent):
        return value
    try:
        return AgentIntent(str(value).strip().lower())
    except ValueError:
        return None


# ---- fillers, greetings --------------------------------------------------------------------

_FILLER_WORDS = frozenset(
    "um umm uh uhh er erm hmm hm mm mmm oh ah ahh well so wait hold on okay ok alright like see "
    "i i'm im we have has want need would could can to a an the it is and but actually let me "
    "think just give you know then now for sorry pardon".split()
)
_SOCIAL_RE = re.compile(
    r"^(hi|hello|hey|hii|namaste|hola|good (morning|afternoon|evening)|thanks?( you)?|thank you( so much)?|"
    r"ok thanks|okay thanks|bye|goodbye|nice|great|cool|good|fine|alright|नमस्ते|ನಮಸ್ಕಾರ|নমস্কার)( there| assistant)?$"
)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", text.lower())


_WAIT_RE = re.compile(r"^(just |give me |hold on |wait )*(a |one )?(sec|second|minute|moment)s?$")


def is_filler(text: str) -> bool:
    """True for hesitations and unfinished fragments such as 'umm', 'wait', 'I have...'."""
    words = _words(text)
    if not words or all(w in _FILLER_WORDS for w in words):
        return True
    return bool(_WAIT_RE.match(" ".join(words)))


def is_social(text: str) -> bool:
    return bool(_SOCIAL_RE.match(re.sub(r"[^\w\s']", "", text.lower()).strip()))


# ---- deterministic intent patterns ---------------------------------------------------------

_MEDICAL_ASK_RE = re.compile(
    r"diagnos(e|is)\b|\bprescribe\b|what (medicine|medication|tablet|drug)s?\b|"
    r"which (medicine|medication|tablet|drug)s?\b|\bdosage\b|what dose|how (much|many) .{0,20}\b(mg|tablet)s?\b|"
    r"should i take\b|symptoms mean|what('s| is) wrong with me|what (do|does) (my|these|this) .{0,20}mean\b|"
    r"interpret (my|the)|(write|give|get) (me )?(a |some )?prescription|is (this|it) (cancer|serious|dangerous)",
    re.IGNORECASE,
)
_TEAM = (
    r"(nurse|nursing|pharmac\w*|lab(oratory)?|billing|front ?desk|reception(ist)?|care team|"
    r"doctor|dr\.?\s*\w+)"
)
_PATTERNS: tuple[tuple[AgentIntent, re.Pattern[str]], ...] = tuple(
    (intent, re.compile(rx, re.IGNORECASE))
    for intent, rx in (
        (
            AgentIntent.CAPABILITIES,
            r"what (all )?(things? )?(that )?(can|could|do) you (do|help)|what (all )?(things? )?(that )?you (can|could) do|what you can do|"
            r"what can i (ask|do|say)|how can you help|what are you (able|capable)|"
            r"what (features|help)|your (features|capabilities)|^\s*help( me)?\s*[.!?]*$|"
            r"what else can you",
        ),
        (
            AgentIntent.READ_CARE_MESSAGES,
            r"(any|new|unread|my|latest) (messages?|replies|reply|updates?)( for me| from|\b)|"
            r"(check|read|open|show|play) (my |the |any )?(new )?(messages?|replies)|"
            rf"(did|has|have|had) (the |my )?{_TEAM} (reply|replied|respond|responded|message|messaged|answer)|"
            rf"anything from (the |my )?{_TEAM}|messages? for me|what did (the |my )?{_TEAM} (say|reply)",
        ),
        (
            AgentIntent.REPLY_CARE_MESSAGE,
            r"\breply (to|with|back)\b|\brespond (to|back)\b|write back|answer (the |that |his |her )?message",
        ),
        (
            AgentIntent.REQUEST_REFILL,
            r"\brefills?\b|\brenew\b.{0,20}(prescription|medicine|medication)|"
            r"(running|ran) out of (my )?(medicine|medication|tablets|pills)|need more of my (medicine|tablets)",
        ),
        (
            AgentIntent.CHECK_PRESCRIPTIONS,
            r"prescriptions?\b|\bmy (medicines?|medications?|tablets)\b|medicines? (ready|status)|"
            r"is my (medicine|medication)",
        ),
        (
            AgentIntent.CHECK_LAB_RESULTS,
            r"(test|lab|blood|urine|scan|x-?ray) (results?|reports?)|\bmy (results?|reports?)\b|"
            r"results? (ready|released)|reports? (ready|released)|what are my (test )?results",
        ),
        (
            AgentIntent.BILLING_QUERY,
            r"(question|query|dispute|issue|problem|doubt|mistake|wrong|incorrect|overcharg\w*|"
            r"complain\w*).{0,40}(bill|invoice|charge|payment)|(bill|invoice|charge|payment).{0,40}"
            r"(wrong|incorrect|mistake|too (high|much)|dispute|overcharg\w*|doesn'?t look right)|ask billing",
        ),
        (
            AgentIntent.CHECK_BILLS,
            r"\b(my|any|pending|outstanding|unpaid|latest|new) (bills?|invoices?|dues?)\b|"
            r"how much (do i owe|is due|i owe)|amount due|balance due|pay my (bill|invoice)|"
            r"how (do|can) i pay|where (do|can) i pay|what do i owe|bills? (due|pending)",
        ),
        (
            AgentIntent.REGISTER_PATIENT,
            r"\bregister (me|for me|myself|as|with|my|him|her|my \w+)\b|can you register|"
            r"(want|need|like|wish) to (pre-?)?register|sign me up|pre-?register|"
            r"(submit|complete|finish|do|start) (my |the )?(hospital |patient )?registration|"
            r"register (a |the )?new patient|registration for me",
        ),
        (
            AgentIntent.REQUEST_CONSULTATION,
            r"(talk|speak|chat|consult|connect)(ing)? (to|with|a|the|my)\b.{0,30}(dr\b|dr\.|doctor|physician|specialist|\w+ologist|surgeon|pediatrician)|"
            r"(video|phone|online|tele|virtual|remote)[- ]?(consult\w*|call|appointment|visit|session)|"
            r"\bteleconsult|consult\w* .{0,25}\b(online|video|phone|remotely)\b|\bcall me back\b|\bcallback\b|"
            r"doctor (to )?call me|see (the |a )?doctor online|"
            r"talk to (dr|doctor)|speak (to|with) (dr|doctor)",
        ),
        (
            AgentIntent.MESSAGE_CARE_TEAM,
            rf"\b(message|text|write to|send (a |an )?(message|note|question)( to)?|contact|inform|let know|"
            rf"tell(?! me\b)|ask|notify|email)\b.{{0,25}}\b{_TEAM}|"
            rf"question (for|to) (the |my )?{_TEAM}|"
            r"\b(send|write|leave|drop) (a |an )?(message|note)\b|"
            r"\bnurse\b.{0,20}\b(call|help|come)\b",
        ),
    )
)
_LEGACY_CHECKS: tuple[tuple[AgentIntent, tuple[str, ...]], ...] = (
    (
        AgentIntent.RESCHEDULE_APPOINTMENT,
        (
            "reschedule",
            "move my appointment",
            "change appointment",
            "reagendar",
            "बदल",
            "ಮುಂದೂಡ",
            "পুনঃনির্ধারণ",
        ),
    ),
    (
        AgentIntent.CANCEL_APPOINTMENT,
        ("cancel my appointment", "cancel appointment", "cancel booking", "रद्द", "ರದ್ದು", "বাতিল"),
    ),
    (
        AgentIntent.CHECK_IN_VISIT,
        ("check me in", "check in for", "hospital check-in", "hospital check in", "i have arrived"),
    ),
)


def detect_agent_intent(text: str) -> AgentIntent:
    """Deterministic intent classifier. Default is conversational guidance, never FAQ."""
    lower = text.lower().strip()
    if has_red_flag(lower):
        return AgentIntent.SYMPTOM_TRIAGE
    if is_filler(lower) or is_social(lower):
        return AgentIntent.SMALL_TALK
    if _MEDICAL_ASK_RE.search(lower):
        return AgentIntent.MEDICAL_CONCERN
    if re.search(r"\b(?:tell me about|profile of|details (?:for|about))\s+dr\.?\s", lower):
        return AgentIntent.FIND_DOCTOR

    for intent, pattern in _PATTERNS:
        if pattern.search(lower):
            return intent

    for intent, keys in _LEGACY_CHECKS:
        if any(k in lower for k in keys):
            return intent

    if (
        "update" in lower
        and any(f in lower for f in ("phone", "language", "address", "profile", "name"))
        or any(
            k in lower
            for k in ("change my phone", "change my preferred language", "change my name")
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

    base = detect_intent_deterministic(text)
    if base == AssistantIntent.MEDICAL_CONCERN:
        return AgentIntent.SYMPTOM_TRIAGE if has_symptom_cue(lower) else AgentIntent.MEDICAL_CONCERN
    if base in {
        AssistantIntent.BOOK_APPOINTMENT,
        AssistantIntent.CHECK_AVAILABILITY,
        AssistantIntent.SEARCH_DOCTORS,
    }:
        return _ASSISTANT_TO_AGENT_MAP[base]
    if has_symptom_cue(lower):
        return AgentIntent.SYMPTOM_TRIAGE
    return _ASSISTANT_TO_AGENT_MAP.get(base, AgentIntent.GENERAL_GUIDANCE)
