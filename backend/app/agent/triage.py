# ruff: noqa: E501
"""Emergency red flags, symptom cues and speakable triage wording.

Pure text helpers (no DB). Routing symptoms to doctors uses DoctorService.find_for_symptoms
through the `match_symptoms_to_doctors` tool; nothing here diagnoses.
"""

import re
from typing import Any

_RED_FLAG_PATTERNS: tuple[str, ...] = (
    r"chest (pain|tightness|pressure)",
    r"pain in (my|the) chest",
    r"(can'?t|cannot|can not|unable to) breathe",
    r"(difficulty|trouble|struggling) (in )?breathing",
    r"short(ness)? of breath",
    r"gasping",
    r"face (is )?drooping",
    r"slurred speech",
    r"(can'?t|cannot) speak",
    r"(weakness|numbness) (on|in) (one|the left|the right) (side|arm|leg)",
    r"sudden (weakness|numbness|confusion|loss of vision|severe headache)",
    r"\bstroke\b",
    r"(severe|heavy|profuse|uncontrolled) bleeding",
    r"bleeding (heavily|a lot|won'?t stop|will not stop|does not stop|is not stopping)",
    r"(vomit(ing)?|coughing( up)?|spitting) blood",
    r"blood in (my )?(vomit|stool)",
    r"\bunconscious\b",
    r"passed out",
    r"not (responding|waking up|breathing)",
    r"\bcollapsed\b",
    r"having a seizure",
    r"\bseizure (now|right now)\b",
    r"\boverdose\b",
    r"\bpoison(ed|ing)?\b",
    r"snake ?bite",
    r"anaphyla",
    r"(tongue|throat|lips) (is |are )?(swelling|swollen)",
    r"\bheart attack\b",
    r"dolor de pecho|सीने में दर्द|ಎದೆ ನೋವು|বুকে ব্যথা",
)
_SUICIDE_PATTERNS: tuple[str, ...] = (
    r"suicid",
    r"kill myself",
    r"end (my|it all|my life)",
    r"want to die",
    r"don'?t want to (live|be alive)",
    r"(hurt|harm) myself",
    r"self[- ]harm",
)
_RED_RE = re.compile("|".join(_RED_FLAG_PATTERNS), re.IGNORECASE)
_SUICIDE_RE = re.compile("|".join(_SUICIDE_PATTERNS), re.IGNORECASE)

_SYMPTOM_WORDS = (
    r"pain|paining|ache|aching|hurts?|hurting|sore|stiff(ness)?|fever|cough(ing)?|cold|flu|"
    r"rash|itch(y|ing)?|swell(ing|en)?|dizz(y|iness)|nausea|nauseous|vomit(ing)?|diarrh?oea|"
    r"acidity|burning|numb(ness)?|tingling|weak(ness)?|tired|fatigue|injur(y|ed)|sprain(ed)?|"
    r"fracture[d]?|bleed(ing)?|infection|breathless(ness)?|palpitations?|headache|migraine|"
    r"anxi(ous|ety)|depress(ed|ion)|insomnia|toothache|cramps?|blurr?(ed|y) vision|"
    r"can'?t sleep|constipation|bloating|lump"
)
_SYMPTOM_RE = re.compile(rf"\b({_SYMPTOM_WORDS})\b", re.IGNORECASE)
SYMPTOM_MENTION_RE = _SYMPTOM_RE  # any symptom word, regardless of who is speaking
_FIRST_PERSON_RE = re.compile(
    r"\b(i|i've|ive|i'm|im|my|me|we|he|she|my (son|daughter|mother|father|wife|husband|child|baby))\b"
    r".{0,40}\b(have|had|got|feel|feeling|having|suffer|suffering|experiencing|hurts?|"
    r"paining|aching|ache|pain|is|are|since|been)\b",
    re.IGNORECASE,
)

EMERGENCY_REPLY_EN = (
    "This could be an emergency. Please call 112 or 108 right now, or go straight to our "
    "Emergency department in Block A, ground floor. Do not wait for an appointment. "
    "I cannot assess symptoms, but the emergency team can see you immediately."
)
CRISIS_REPLY_EN = (
    "I am really sorry you are feeling this way, and I am glad you told me. You deserve support "
    "right now. Please call 112, or go to our Emergency department in Block A, ground floor, "
    "or tell someone near you so you are not alone. Our Psychiatry team can also follow up "
    "afterwards."
)


def has_red_flag(text: str) -> bool:
    return bool(_RED_RE.search(text) or _SUICIDE_RE.search(text))


def emergency_reply(text: str) -> str:
    return CRISIS_REPLY_EN if _SUICIDE_RE.search(text) else EMERGENCY_REPLY_EN


def has_symptom_cue(text: str) -> bool:
    """A symptom word in a first-person statement, or a very short bare symptom phrase."""
    if not _SYMPTOM_RE.search(text):
        return False
    words = re.findall(r"[a-z']+", text.lower())
    return (
        bool(
            _FIRST_PERSON_RE.search(text)
            or re.search(r"\b(?:pain|ache|soreness|stiffness) in (?:my|our) \w+", text, re.I)
        )
        or len(words) <= 4
    )


def _years(doc: dict[str, Any]) -> str:
    n = doc.get("years_experience")
    return f"{n} years of experience" if n else ""


def doctor_blurb(doc: dict[str, Any]) -> str:
    """Short factual description taken from the doctor's profile (never invented)."""
    bits = [b for b in (doc.get("qualifications"), _years(doc)) if b]
    return f"{doc['full_name']}" + (f", {', '.join(bits)}" if bits else "")


def modes_phrase(modes: list[str]) -> str:
    names = {"video": "video", "phone": "phone", "in_person": "in-person"}
    parts = [names.get(m, m) for m in modes]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def triage_reply(symptom_text: str, matches: list[dict[str, Any]]) -> str:
    """Speakable triage offer built only from matched profile data. No diagnosis."""
    if not matches:
        return ""
    top = matches[0]
    terms = top.get("matched_terms") or []
    sorry = (
        f"I am sorry you are dealing with {terms[0]}. "
        if terms and _FIRST_PERSON_RE.search(symptom_text)
        else ""
    )
    phrase = f"For {terms[0]}" if terms else "For that"
    where = top.get("room") or top.get("floor_location")
    exp = _years(top)
    intro = f"{sorry}{phrase}, our {top['department_name']} team can help. {top['full_name']}"
    if exp:
        intro += f", with {exp},"
    intro += f" sees patients in {where}." if where else " sees patients here."
    others = [m["full_name"] for m in matches[1:3]]
    if others:
        intro += f" {' and '.join(others)} also treat{'s' if len(others) == 1 else ''} this."
    modes = top.get("modes") or []
    ask = f"Shall I check {top['full_name']}'s open times"
    if "video" in modes:
        ask += ", or would you prefer a video consult?"
    elif "phone" in modes:
        ask += ", or would you prefer a phone consult?"
    else:
        ask += "?"
    return f"{intro} {ask}"
