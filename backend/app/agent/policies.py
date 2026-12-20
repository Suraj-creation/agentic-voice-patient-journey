import enum
import re
from typing import Literal

from app.core.exceptions import ForbiddenError
from app.modules.auth.models import User, UserRole


class ActionRiskTier(str, enum.Enum):
    """Safety classification controlling autonomous vs confirmation-gated tools."""

    READ_LOW_RISK = "read_low_risk"
    CONFIRMATION_REQUIRED = "confirmation_required"
    STAFF_ONLY = "staff_only"


_CONFIRM_PHRASES_EN = (
    "yes",
    "yes, book it",
    "yes book it",
    "confirm",
    "confirm it",
    "confirm the appointment",
    "confirm booking",
    "confirm cancellation",
    "confirm reschedule",
    "yes, reschedule",
    "please confirm",
    "book it",
    "go ahead",
    "proceed",
    "yeah",
    "yep",
    "i confirm",
    "confirmed",
)
# After a confirm phrase only these filler words may follow ("yes, please book it").
# Anything else ("yes, but make it 3 pm") is not a clean confirmation.
_CONFIRM_FILLER = frozenset(
    "please thanks thank you book it confirm go ahead proceed that works is right "
    "correct the appointment yes yeah yep sure i send submit do request message reply".split()
)
_CONFIRM_PHRASES_INDIC = (
    "हाँ",
    "हां",
    "बुक करें",
    "कन्फर्म करें",
    "पक्का करें",
    "ಹೌದು",
    "ಬುಕ್ ಮಾಡಿ",
    "ದೃಢೀಕರಿಸಿ",
    "হ্যাঁ",
    "বুক করুন",
    "নিশ্চিত করুন",
)

_REJECT_PHRASES_EN = (
    "no",
    "no thanks",
    "cancel",
    "don't book",
    "do not book",
    "decline",
    "reject",
    "never mind",
    "skip",
    "not now",
)
_REJECT_PHRASES_INDIC = (
    "नहीं",
    "रद्द करें",
    "बुक मत करें",
    "ಬೇಡ",
    "ರದ್ದುಮಾಡಿ",
    "ನಾ",
    "না",
    "বাতিল করুন",
)


class ToolPermissionPolicy:
    """Hard runtime permission & confirmation guard for every agent tool."""

    @staticmethod
    def authorize(
        *,
        actor: User,
        risk_tier: ActionRiskTier,
        allowed_roles: tuple[UserRole, ...],
        explicit_approval_granted: bool = False,
    ) -> None:
        if actor.role not in allowed_roles:
            raise ForbiddenError("You do not have permission to execute this agent tool.")
        if risk_tier == ActionRiskTier.STAFF_ONLY and actor.role == UserRole.PATIENT:
            raise ForbiddenError("This action is restricted to authorised hospital staff.")
        if risk_tier == ActionRiskTier.CONFIRMATION_REQUIRED and not explicit_approval_granted:
            raise ForbiddenError(
                "Explicit patient confirmation is required before executing this action."
            )

    @staticmethod
    def classify_confirmation_reply(
        text: str,
        *,
        speech_confidence: float | None = None,
        min_speech_confidence: float = 0.6,
    ) -> Literal["confirm", "reject", "ambiguous"]:
        """Classify unambiguous human approval vs rejection; never guess on ambiguity."""
        if speech_confidence is not None and speech_confidence < min_speech_confidence:
            return "ambiguous"
        if any(marker in text.lower() for marker in ("[inaudible]", "[unclear]", "???")):
            return "ambiguous"

        clean = re.sub(r"[.!?,।]+$", "", text.strip().lower())
        clean = re.sub(r"^(?:oh|okay|ok)[,\s]+(?=(?:yes|yeah|yep)\b)", "", clean)
        if not clean:
            return "ambiguous"

        # Questions, conditional inquiries, or availability checks must never confirm a write.
        if "?" in text or any(
            q in clean
            for q in ("available", "availability", "what", "when", "which", "maybe", "later")
        ):
            return "ambiguous"

        for phrase in _REJECT_PHRASES_EN:
            if re.fullmatch(rf"{re.escape(phrase)}(?:\s+please)?", clean) or clean.startswith(
                f"{phrase},"
            ):
                return "reject"
        if any(phrase in text for phrase in _REJECT_PHRASES_INDIC):
            return "reject"

        # Transcription can insert a sentence break inside an otherwise explicit approval.
        if re.fullmatch(
            r"(?:yes|yeah|yep)[.!]\s+(?:please\s+)?"
            r"(?:book it|confirm(?: it| the appointment)?|go ahead|send it|proceed)",
            clean,
        ):
            return "confirm"
        if re.search(r"\d", clean):
            return "ambiguous"

        for phrase in _CONFIRM_PHRASES_EN:
            if clean == phrase or clean.startswith((f"{phrase},", f"{phrase} ")):
                rest = re.findall(r"[a-z']+", clean[len(phrase) :])
                if all(w in _CONFIRM_FILLER for w in rest):
                    return "confirm"
        if len(text.split()) <= 4 and any(phrase in text for phrase in _CONFIRM_PHRASES_INDIC):
            return "confirm"

        return "ambiguous"
