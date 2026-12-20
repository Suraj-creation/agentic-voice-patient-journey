"""Recognize common conversational requests before splitting speech into clauses."""

import re

BOOKING_REQUEST = re.compile(
    r"\b(?:i (?:have|need|want|would like) to (?:book|schedule)|"
    r"(?:can|could|would) you (?:\w+ ){0,3}(?:book|schedule)|"
    r"(?:^|[.!?,]\s*)?(?:please |just )?book(?: me| (?:an|the|any|a|it|now|dr|doctor)\b))",
    re.I,
)
FLEXIBLE_SLOT = re.compile(
    r"\b(?:earliest|first available|next available|as soon as possible|any ?time|any day|"
    r"any (?:open |available |free )?(?:appointment|slot)|"
    r"whenever(?: it(?:'s| is) (?:available|free))?|whatever(?: is| slot is) (?:free|available))\b",
    re.I,
)
OTHER_PATIENT_SLOT = re.compile(
    r"\b(?:who (?:has )?booked|who (?:has|took|reserved) (?:that|the|my|\d)|"
    r"whose (?:appointment|booking|slot))\b",
    re.I,
)
PENDING_REPORT = re.compile(
    r"\b(?:when|ready|released|prepare[ds]?|given|received?|status|done|available|"
    r"how (?:long|soon)|is there|any|gone (?:through|with))\b",
    re.I,
)
REPORT_WORDS = re.compile(r"\b(?:reports?|(?:lab|test|blood) results?|blood test results?)\b", re.I)
_PERSONAL_REPORT = re.compile(
    r"\b(?:my|mine|for me|to me|to us|to you|have you|is there any|are there any|"
    r"report(?:s)? that (?:has|have) been given to|"
    r"(?:which|what) (?:lab )?(?:reports?|results?)|(?:will|would|can) i (?:get|receive|see)|"
    r"i (?:would|will) be (?:getting|receiving))\b",
    re.I,
)
_BOOKING_EXCLUSIONS = re.compile(
    r"\b(?:how (?:do|can|should) i|how to|who (?:has )?booked|"
    r"don't|do not|not yet|cancel|reschedule|instead of booking|if i (?:ask|say))\b",
    re.I,
)
_AUTO_BOOK_EXCLUSIONS = re.compile(
    r"\b(?:maybe|might|not sure|wait|hold off|could i|can i|before|after|only if|unless|"
    r"except|other than|video|phone|online|first tell me|what if|(?:said|told me|asked me) to)\b",
    re.I,
)
_DIRECT_BOOK = re.compile(
    r"(?:^|[.!?,])\s*(?:(?:okay|ok|oh|yes|sure|please|just)\b[\s,]+)*"
    r"(?:(?:can|could|would) you (?:please )?)?book\b",
    re.I,
)


def requests_booking(text: str) -> bool:
    return bool(BOOKING_REQUEST.search(text)) and not _BOOKING_EXCLUSIONS.search(text)


def authorizes_flexible_booking(text: str) -> bool:
    """A direct instruction, with permission to pick an open slot."""
    return (
        requests_booking(text)
        and bool(_DIRECT_BOOK.search(text))
        and bool(FLEXIBLE_SLOT.search(text))
        and not _AUTO_BOOK_EXCLUSIONS.search(text)
    )


def asks_for_personal_report_status(text: str) -> bool:
    return bool(
        REPORT_WORDS.search(text) and PENDING_REPORT.search(text) and _PERSONAL_REPORT.search(text)
    ) and not re.search(
        r"\b(?:interpret|mean(?:s|ing)?|someone else|another patient)\b", text, re.I
    )


_REPORT_TESTS = (
    ("Vitamin D", r"\bvitamin d\b"),
    ("HbA1c", r"\b(?:hba1c|a1c)\b"),
    ("thyroid", r"\b(?:thyroid|tsh)\b"),
    ("urinalysis", r"\b(?:urinalysis|urine (?:test|report))\b"),
    ("complete blood count", r"\b(?:cbc|complete blood count)\b"),
    ("lipid", r"\b(?:lipid|cholesterol)\b"),
    ("MRI", r"\bmri\b"),
    ("CT", r"\bct (?:scan|report|result)\b"),
)


def named_report_test(text: str) -> str | None:
    return next((name for name, pattern in _REPORT_TESTS if re.search(pattern, text, re.I)), None)
