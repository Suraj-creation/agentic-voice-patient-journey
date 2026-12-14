import enum
import re


def _matches_any(lower: str, markers: tuple[str, ...]) -> bool:
    for marker in markers:
        if marker.isascii():
            if re.search(rf"\b{re.escape(marker)}\b", lower):
                return True
        elif marker in lower:
            return True
    return False


class AssistantIntent(str, enum.Enum):
    """Canonical intents supported by the AI orchestration layer."""

    BOOK_APPOINTMENT = "book_appointment"
    SEARCH_DOCTORS = "search_doctors"
    CHECK_AVAILABILITY = "check_availability"
    CHECK_APPOINTMENT = "check_appointment"
    CHECK_JOURNEY_STATUS = "check_journey_status"
    CHECK_REGISTRATION_STATUS = "check_registration_status"
    CHECK_QUEUE_STATUS = "check_queue_status"
    DISCHARGE_INSTRUCTIONS = "discharge_instructions"
    CHECK_FOLLOW_UP = "check_follow_up"
    HOSPITAL_FAQ = "hospital_faq"
    MEDICAL_CONCERN = "medical_concern"
    GENERAL_GUIDANCE = "general_guidance"


def detect_language(text: str) -> str:
    """Detect English, Hindi, Kannada, Bengali, or Spanish from Unicode scripts & markers."""
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    if any("\u0c80" <= ch <= "\u0cff" for ch in text):
        return "kn"
    if any("\u0980" <= ch <= "\u09ff" for ch in text):
        return "bn"

    lower = text.lower()
    spanish_markers = (
        "hola",
        "cita",
        "citas",
        "médico",
        "medico",
        "registro",
        "cola",
        "turno",
        "alta",
        "seguimiento",
        "cuándo",
        "cuando",
        "quiero",
        "necesito",
        "documentos",
        "cardiólogo",
        "cardiologo",
    )
    if _matches_any(lower, spanish_markers) or any(ch in lower for ch in ("¿", "¡", "ñ")):
        return "es"
    return "en"


def detect_intent_deterministic(text: str) -> AssistantIntent:
    """Deterministic multilingual fallback intent classifier."""
    lower = text.lower()

    # 1. Medical diagnosis, prescriptions, and clinical red-flag routing always take top priority
    medical_markers = (
        "chest pain",
        "shortness of breath",
        "can't breathe",
        "cannot breathe",
        "severe pain",
        "bleeding",
        "emergency",
        "diagnose",
        "diagnosis",
        "prescribe",
        "prescription",
        "what medicine",
        "which medication",
        "dosage",
        "symptoms mean",
        "dolor de pecho",
        "receta",
        "diagnóstico",
        "diagnostico",
        "सीने में दर्द",
        "दवा लिख",
        "निदान",
        "ಎದೆ ನೋವು",
        "ಔಷಧಿ ಬರೆಯಿರಿ",
        "ರೋಗನಿರ್ಣಯ",
        "বুকে ব্যথা",
        "ওষুধ লিখুন",
        "রোগ নির্ণয়",
    )
    if any(m in lower for m in medical_markers):
        return AssistantIntent.MEDICAL_CONCERN

    # 2. Discharge instructions lookup / explanation (clinical safety gated)
    if any(
        k in lower
        for k in (
            "my discharge instructions",
            "explain my discharge",
            "explain discharge",
            "understand my discharge",
            "read my discharge",
            "translate my discharge",
            "discharge summary",
            "show discharge",
        )
    ):
        return AssistantIntent.DISCHARGE_INSTRUCTIONS

    # 3. Doctor search
    if any(
        k in lower
        for k in (
            "show me",
            "find doctor",
            "find a doctor",
            "list doctor",
            "cardiologist",
            "dermatologist",
            "doctors",
            "specialists",
            "médicos",
            "medicos",
            "cardiólogos",
            "cardiologos",
            "डॉक्टर",
            "कार्डियोलॉजिस्ट",
            "ಹೃದ್ರೋಗ ತಜ್ಞ",
            "কার্ডিওলজিস্ট",
        )
    ):
        if "book" not in lower and "reservar" not in lower and "बुक" not in lower:
            if not any(loc in lower for loc in ("where is", "floor", "location", "building")):
                return AssistantIntent.SEARCH_DOCTORS

    # 4. Hospital Knowledge Base / FAQ policies
    faq_keys = (
        "document",
        "documents",
        "need for registration",
        "required for registration",
        "documentos",
        "after discharge",
        "what happens after",
        "discharge procedure",
        "visiting hours",
        "visiting hour",
        "icu visiting",
        "where is",
        "floor",
        "building",
        "location",
        "locations",
        "parking",
        "wifi",
        "wi-fi",
        "cafeteria",
        "insurance",
        "billing",
        "copay",
        "co-pay",
        "cancellation policy",
        "cancel policy",
        "late policy",
        "policy",
        "policies",
        "faq",
        "alta",
        "डिस्चार्ज के बाद",
        "मिलने का समय",
        "दस्तावेज़",
        "ವಿಭಾಗ",
        "ಭೇಟಿ ಸಮಯ",
        "ಸাক্ষাতের",
        "বীমা",
    )
    if _matches_any(lower, faq_keys):
        return AssistantIntent.HOSPITAL_FAQ

    # 5. Queue status
    queue_keys = ("queue", "ticket", "wait time", "position", "cola", "turno", "कतार", "ಸರತಿ", "সারি")
    if _matches_any(lower, queue_keys):
        return AssistantIntent.CHECK_QUEUE_STATUS

    # 6. Follow-up status
    if any(
        k in lower
        for k in (
            "when is my follow",
            "my follow-up",
            "my follow up",
            "follow-up",
            "follow up",
            "followup",
            "seguimiento",
            "फ़ॉलो-अप",
            "ಫಾಲೋ-ಅಪ್",
            "ফলো-আপ",
        )
    ):
        if "policy" in lower or "policies" in lower:
            return AssistantIntent.HOSPITAL_FAQ
        return AssistantIntent.CHECK_FOLLOW_UP

    # 7. Registration status
    reg_status_keys = (
        "registration status",
        "my registration",
        "verified",
        "registro",
        "पंजीकरण",
        "ನೋಂದಣಿ",
        "নিবন্ধন",
    )
    if any(k in lower for k in reg_status_keys):
        return AssistantIntent.CHECK_REGISTRATION_STATUS

    # 8. Personal appointment lookup
    if any(
        k in lower
        for k in (
            "when is my appointment",
            "my appointment",
            "my appointments",
            "next appointment",
            "cuándo es mi cita",
            "cuando es mi cita",
            "mi cita",
            "मेरा अपॉइंटमेंट कब",
        )
    ):
        return AssistantIntent.CHECK_APPOINTMENT

    # 9. Journey status
    if any(k in lower for k in ("journey", "stage", "progress", "etapa", "recorrido", "यात्रा")):
        return AssistantIntent.CHECK_JOURNEY_STATUS

    # 10. Availability inquiry
    if any(k in lower for k in ("available slots", "availability", "open slots", "disponibilidad")):
        return AssistantIntent.CHECK_AVAILABILITY

    # 11. Appointment booking
    if any(
        k in lower
        for k in (
            "book",
            "schedule an appointment",
            "make an appointment",
            "want an appointment",
            "reservar",
            "quiero una cita",
            "अपॉइंटमेंट बुक",
        )
    ):
        return AssistantIntent.BOOK_APPOINTMENT

    # 12. Simple greeting -> general guidance
    greetings = ("hi", "hello", "hey", "help", "namaste", "hola", "नमस्ते", "ನಮಸ್ಕಾರ", "নমস্কার")
    stripped = lower.strip("?!. ")
    if stripped in greetings:
        return AssistantIntent.GENERAL_GUIDANCE

    # Any other informational question is routed through RAG knowledge retrieval
    return AssistantIntent.HOSPITAL_FAQ
