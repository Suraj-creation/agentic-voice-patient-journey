import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from app.modules.ai_assistant.intent import detect_language

MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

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
    "pediatrics": "Pediatrics",
    "pediatrician": "Pediatrics",
}

WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
WEEKDAY_RE = re.compile(
    r"\b(?:(next|this|coming)\s+)?(" + "|".join(WEEKDAYS) + r")\b", re.IGNORECASE
)
ORDINALS = {
    "first": 1,
    "1st": 1,
    "second": 2,
    "2nd": 2,
    "third": 3,
    "3rd": 3,
    "fourth": 4,
    "4th": 4,
    "fifth": 5,
    "5th": 5,
    "sixth": 6,
    "6th": 6,
}
# "the first slot", "second one", "first available" - or a bare "first" / "the second".
ORDINAL_RE = re.compile(
    r"\b(" + "|".join(ORDINALS) + r")\s+(?:slot|one|option|time|available|doctor)\b",
    re.IGNORECASE,
)
BARE_ORDINAL_RE = re.compile(
    r"^\s*(?:the\s+)?(" + "|".join(ORDINALS) + r")\s*[.!]?\s*$",
    re.IGNORECASE,
)
EARLIEST_RE = re.compile(r"\b(earliest|soonest|any time|anytime)\b", re.IGNORECASE)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)(?:\s*,?\s*(\d{4}))?\b",
    re.IGNORECASE,
)
MONTH_DAY_RE = re.compile(
    r"\b([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?\b",
    re.IGNORECASE,
)
SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
# "on 16th", "the 16th", "on the 16": a day of month with no month named.
BARE_DAY_RE = re.compile(
    r"\b(?:on\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?|(?:the\s+)?(\d{1,2})(?:st|nd|rd|th))\b"
    r"(?!\s*(?::|am\b|pm\b|o'?\s?clock|slot|option|one\b|visit|time|floor|dose|week|"
    r"day\b|tablet|year|month|appointment|doctor|person|attempt))",
    re.IGNORECASE,
)
# "2 in the afternoon", "5 o'clock in the evening", "10 in the morning".
HOUR_IN_PART_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(?:o'?\s?clock\s*)?(?:in\s+the\s+|at\s+)?"
    r"(morning|afternoon|evening|night)\b",
    re.IGNORECASE,
)
AM_PM_TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)
TIME_24_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
SLOT_NUM_RE = re.compile(r"\b(?:slot|option)\s*#?(\d+)\b", re.IGNORECASE)
DOCTOR_NAME_RE = re.compile(
    r"\b(?:dr\.?|doctor)\s+([a-z][a-z\-]+(?:\s+[a-z][a-z\-]+)?)\b",
    re.IGNORECASE,
)

_NOT_A_NAME_START = {
    "who", "that", "which", "whom", "whose", "to", "about", "please", "and", "or", "but",
    "can", "could", "should", "would", "has", "have", "had", "does", "do", "did", "are",
    "said", "says", "told", "if", "so", "near", "in", "of", "from", "me", "my", "the", "a",
}  # fmt: skip

# Stopwords that commonly follow "Dr." in English phrases like "Dr. is available"
_DOCTOR_STOPWORDS = {
    "is",
    "was",
    "will",
    "available",
    "tomorrow",
    "today",
    "on",
    "at",
    "for",
    "with",
    "next",
    "online",
    "video",
    "phone",
    "please",
    "about",
    "regarding",
    "now",
    "again",
    "tonight",
    "consult",
    "consultation",
    "appointment",
    "call",
    "and",
    "or",
    "the",
    "if",
    "can",
    "to",
    "later",
    "soon",
    "by",
    "via",
    "over",
    "from",
    "in",
    "of",
    "my",
    "that",
    "who",
    "what",
    "which",
    "how",
    "when",
    "why",
    "so",
    "sit",
    "sits",
    "located",
    "room",
    "work",
    "works",
    "sees",
    "see",
    *MONTH_MAP.keys(),
}


class BookingEntityResolution(BaseModel):
    """Structured date/time/doctor resolution anchored to Asia/Kolkata."""

    detected_language: str = "en"
    department_or_specialisation: str | None = None
    doctor_name: str | None = None
    preferred_date: date | None = None
    preferred_time: str | None = None
    time_window: tuple[str, str] | None = None
    slot_index: int | None = Field(default=None, ge=1, le=20)
    reason_for_visit: str | None = None
    timezone_name: str = "Asia/Kolkata"


def _resolve_day_month(
    *,
    day_val: int,
    month_name: str,
    year_val: int | None,
    today_local: date,
) -> date | None:
    month = MONTH_MAP.get(month_name.lower())
    if month is None:
        return None
    target_year = year_val if year_val is not None else today_local.year
    try:
        candidate = date(target_year, month, day_val)
    except ValueError:
        return None
    if year_val is None and candidate < today_local:
        # Roll forward only when patient gave month+day without year and date passed this year.
        try:
            candidate = date(today_local.year + 1, month, day_val)
        except ValueError:
            return None
    return candidate


def normalize_spoken_date_time(text: str) -> str:
    """Normalize punctuation in common speech-to-text date and time formats."""
    text = re.sub(r"\b([ap])\.m\.?", r"\1m", text, flags=re.IGNORECASE)
    months = "|".join(month for month in MONTH_MAP if len(month) <= 4)
    return re.sub(rf"\b({months})\.(?=\s+\d{{1,2}}\b)", r"\1", text, flags=re.IGNORECASE)


def resolve_booking_entities(
    text: str,
    *,
    timezone_name: str = "Asia/Kolkata",
    reference_now: datetime | None = None,
) -> BookingEntityResolution:
    """Resolve doctor, department, relative/calendar date, and 24h time in local TZ."""
    tz = ZoneInfo(timezone_name)
    now_local = reference_now.astimezone(tz) if reference_now else datetime.now(tz)
    today_local = now_local.date()

    # Speech transcripts often say "2 p.m." / "10 a.m."
    clean = normalize_spoken_date_time(text.strip())
    lower = clean.lower()
    lang = detect_language(clean)

    speciality: str | None = None
    for kw, canonical in SPECIALITY_KEYWORDS.items():
        if kw in lower:
            speciality = canonical
            break

    resolved_date: date | None = None
    iso_match = ISO_DATE_RE.search(clean)
    if iso_match:
        try:
            resolved_date = date.fromisoformat(iso_match.group(1))
        except ValueError:
            resolved_date = None
    if resolved_date is None:
        for dm in DAY_MONTH_RE.finditer(clean):
            if dm.group(2).lower() in MONTH_MAP:
                year_v = int(dm.group(3)) if dm.group(3) else None
                resolved_date = _resolve_day_month(
                    day_val=int(dm.group(1)),
                    month_name=dm.group(2),
                    year_val=year_v,
                    today_local=today_local,
                )
                if resolved_date is not None:
                    break
    if resolved_date is None:
        for md in MONTH_DAY_RE.finditer(clean):
            if md.group(1).lower() in MONTH_MAP:
                year_v = int(md.group(3)) if md.group(3) else None
                resolved_date = _resolve_day_month(
                    day_val=int(md.group(2)),
                    month_name=md.group(1),
                    year_val=year_v,
                    today_local=today_local,
                )
                if resolved_date is not None:
                    break
    if resolved_date is None and (sd := SLASH_DATE_RE.search(clean)):
        try:
            resolved_date = date(int(sd.group(3)), int(sd.group(2)), int(sd.group(1)))
        except ValueError:
            resolved_date = None
    if resolved_date is None and (bd := BARE_DAY_RE.search(clean)):
        day_v = int(bd.group(1) or bd.group(2))
        if 1 <= day_v <= 31:
            y, m = today_local.year, today_local.month
            for _ in range(3):  # this month if still ahead, else the next month that has it
                try:
                    cand = date(y, m, day_v)
                except ValueError:
                    cand = None
                if cand is not None and cand >= today_local:
                    resolved_date = cand
                    break
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    if resolved_date is None and (
        "day after tomorrow" in lower or "परसों" in clean or "ನಾಡಿದ್ದು" in clean or "পরশু" in clean
    ):
        resolved_date = today_local + timedelta(days=2)
    elif resolved_date is None and (
        "tomorrow" in lower
        or "mañana" in lower
        or "कल" in clean
        or "ನಾಳೆ" in clean
        or "আগামীকাল" in clean
    ):
        resolved_date = today_local + timedelta(days=1)
    elif resolved_date is None and (
        "today" in lower or "hoy" in lower or "आज" in clean or "ಇಂದು" in clean or "আজ" in clean
    ):
        resolved_date = today_local

    if resolved_date is None and (wd := WEEKDAY_RE.search(clean)):
        target_wd = WEEKDAYS[wd.group(2).lower()]
        ahead = (target_wd - today_local.weekday()) % 7
        if ahead == 0 and (wd.group(1) or "").lower() != "this":
            ahead = 7  # naming today's weekday means a week from now; "today" says today
        resolved_date = today_local + timedelta(days=ahead)

    resolved_time: str | None = None
    time_window: tuple[str, str] | None = None
    ampm = AM_PM_TIME_RE.search(clean)
    if ampm:
        hour = int(ampm.group(1))
        minute = int(ampm.group(2) or 0)
        meridiem = ampm.group(3).lower()
        if 1 <= hour <= 12 and 0 <= minute <= 59:
            if meridiem == "am":
                hour_24 = 0 if hour == 12 else hour
            else:
                hour_24 = 12 if hour == 12 else hour + 12
            resolved_time = f"{hour_24:02d}:{minute:02d}"
    elif t24 := TIME_24_RE.search(clean):
        resolved_time = f"{int(t24.group(1)):02d}:{int(t24.group(2)):02d}"
    elif hp := HOUR_IN_PART_RE.search(clean):
        hour, minute, part = int(hp.group(1)), int(hp.group(2) or 0), hp.group(3).lower()
        if 1 <= hour <= 12 and 0 <= minute <= 59:
            if part in {"afternoon", "evening", "night"} and hour < 12:
                hour += 12
            resolved_time = f"{hour:02d}:{minute:02d}"
    elif "morning" in lower or "सुबह" in clean or "ಬೆಳಿಗ್ಗೆ" in clean or "সকাল" in clean:
        time_window = ("08:00", "12:00")
    elif "afternoon" in lower or "दोपहर" in clean or "ಮಧ್ಯಾಹ್ನ" in clean or "দুপুর" in clean:
        time_window = ("12:00", "17:00")
    elif "evening" in lower or "शाम" in clean or "ಸಂಜೆ" in clean or "সন্ধ্যা" in clean:
        time_window = ("17:00", "21:00")

    slot_index: int | None = None
    slot_m = SLOT_NUM_RE.search(clean)
    if slot_m and len(slot_m.group(1)) <= 2 and 1 <= int(slot_m.group(1)) <= 20:
        slot_index = int(slot_m.group(1))
    elif ord_m := (ORDINAL_RE.search(clean) or BARE_ORDINAL_RE.search(clean)):
        slot_index = ORDINALS[ord_m.group(1).lower()]
    elif EARLIEST_RE.search(clean):
        slot_index = 1

    doctor_name: str | None = None
    doc_m = DOCTOR_NAME_RE.search(clean)
    if doc_m and doc_m.group(1).split()[0].lower() in _NOT_A_NAME_START:
        doc_m = None  # "a doctor who treats...", "doctor to see me": no name follows
    if doc_m:
        tokens = [t for t in doc_m.group(1).split() if t.lower() not in _DOCTOR_STOPWORDS]
        # Strip trailing prepositions if captured as second token (e.g., "Dr. Sharma on")
        while tokens and tokens[-1].lower() in {"on", "at", "for", "tomorrow", "today"}:
            tokens.pop()
        if tokens:
            doctor_name = f"Dr. {' '.join(t.capitalize() for t in tokens)}"

    return BookingEntityResolution(
        detected_language=lang,
        department_or_specialisation=speciality,
        doctor_name=doctor_name,
        preferred_date=resolved_date,
        preferred_time=resolved_time,
        time_window=time_window,
        slot_index=slot_index,
        timezone_name=timezone_name,
    )
