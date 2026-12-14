import re
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.modules.ai_assistant.intent import detect_language


class ExtractedEntities(BaseModel):
    """Structured entities extracted from a patient message."""

    detected_language: str = Field(default="en", min_length=2, max_length=10)
    department_or_specialisation: str | None = Field(default=None, max_length=120)
    doctor_name: str | None = Field(default=None, max_length=120)
    preferred_date: date | None = None
    preferred_time: str | None = Field(default=None, max_length=16)
    slot_index: int | None = Field(default=None, ge=1, le=20)
    reason_for_visit: str | None = Field(default=None, max_length=300)


SPECIALITY_KEYWORDS: dict[str, str] = {
    "cardiologist": "Cardiology",
    "cardiologists": "Cardiology",
    "cardiology": "Cardiology",
    "cardiólogo": "Cardiology",
    "cardiologo": "Cardiology",
    "कार्डियोलॉजिस्ट": "Cardiology",
    "हृदय": "Cardiology",
    "ಹೃದ್ರೋಗ": "Cardiology",
    "কার্ডিওলজিস্ট": "Cardiology",
    "হৃদরোগ": "Cardiology",
    "heart": "Cardiology",
    "dermatologist": "Dermatology",
    "dermatology": "Dermatology",
    "skin": "Dermatology",
    "general": "General Medicine",
    "neurology": "Neurology",
    "neurologist": "Neurology",
    "orthopedics": "Orthopedics",
    "orthopedic": "Orthopedics",
}

DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
TIME_PATTERN = re.compile(r"\b(\d{1,2}:\d{2})\b")
SLOT_NUM_PATTERN = re.compile(r"\bslot\s*#?(\d+)\b", re.IGNORECASE)
DOCTOR_PATTERN = re.compile(r"\b(Dr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b")


def extract_entities_deterministic(text: str) -> ExtractedEntities:
    """Extract dates, times, specialties, doctor names, and language safely."""
    lower = text.lower()
    lang = detect_language(text)

    speciality: str | None = None
    for kw, canonical in SPECIALITY_KEYWORDS.items():
        if kw in lower:
            speciality = canonical
            break

    pref_date: date | None = None
    date_match = DATE_PATTERN.search(text)
    if date_match:
        try:
            pref_date = date.fromisoformat(date_match.group(1))
        except ValueError:
            pref_date = None
    elif "today" in lower or "hoy" in lower or "आज" in lower or "ಇಂದು" in lower or "আজ" in lower:
        pref_date = date.today()
    elif (
        "tomorrow" in lower
        or "mañana" in lower
        or "कल" in lower
        or "ನಾಳೆ" in lower
        or "আগামীকাল" in lower
    ):
        pref_date = date.today() + timedelta(days=1)

    pref_time: str | None = None
    time_match = TIME_PATTERN.search(text)
    if time_match:
        pref_time = time_match.group(1)

    slot_index: int | None = None
    slot_match = SLOT_NUM_PATTERN.search(text)
    if slot_match:
        slot_index = int(slot_match.group(1))

    doc_name: str | None = None
    doc_match = DOCTOR_PATTERN.search(text)
    if doc_match:
        doc_name = doc_match.group(1)

    return ExtractedEntities(
        detected_language=lang,
        department_or_specialisation=speciality,
        doctor_name=doc_name,
        preferred_date=pref_date,
        preferred_time=pref_time,
        slot_index=slot_index,
    )
