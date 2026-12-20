import re
from dataclasses import dataclass
from unicodedata import decimal

from app.core.exceptions import ValidationDomainError

# Numbers, time tokens, and clinical dosage units that must never be silently altered.
_NUMBER_TOKEN_PATTERN = re.compile(r"\b\d+(?:[:./-]\d+)?\b")
_ROOM_CODE = re.compile(r"\b[A-D]-(?:B\d{2}|\d{3})\b")
_DOSAGE_UNIT_PATTERN = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(mg|mcg|ml|g|iu|tablets?|capsules?)\b", re.I
)

_ENGLISH_NEGATIONS = ("do not", "don't", "never", "cannot", "must not", "avoid")
_TARGET_NEGATION_MARKERS: dict[str, tuple[str, ...]] = {
    "hi": ("नहीं", "मत", "कभी नहीं", "बचें", "मना", "do not", "never"),
    "kn": ("ಬೇಡ", "ಇಲ್ಲ", "ಮಾಡಬೇಡಿ", "ತಪ್ಪಿಸಿ", "do not", "never"),
    "bn": ("না", "করবেন না", "কখনোই", "এড়িয়ে চলুন", "do not", "never"),
    "en": _ENGLISH_NEGATIONS,
    "es": ("no ", "nunca", "evite", "prohibido", "jamás"),
}


@dataclass(frozen=True)
class TranslationValidationResult:
    is_valid: bool
    reason: str | None = None
    safe_text: str = ""


def _decimal_digits(text: str) -> str:
    """Compare equivalent Unicode decimal digits without altering the displayed translation."""
    return "".join(str(decimal(ch)) if ch.isdecimal() else ch for ch in text)


class TranslationSafetyValidator:
    """Detects corrupted, dosage-altering, or negation-dropping machine translations."""

    @staticmethod
    def validate(
        *,
        source_text: str,
        translated_text: str,
        source_language: str,
        target_language: str,
    ) -> TranslationValidationResult:
        clean_src = source_text.strip()
        clean_tgt = translated_text.strip()

        if not clean_tgt:
            return TranslationValidationResult(
                is_valid=False,
                reason="empty_translation",
                safe_text=clean_src,
            )

        if source_language == target_language:
            return TranslationValidationResult(is_valid=True, safe_text=clean_tgt)

        if _ROOM_CODE.findall(clean_src) != _ROOM_CODE.findall(clean_tgt):
            return TranslationValidationResult(
                is_valid=False, reason="room_code_mismatch", safe_text=clean_src
            )

        numeric_src = _decimal_digits(clean_src)
        numeric_tgt = _decimal_digits(clean_tgt)
        # 1. Verify dosage measurements if present in source
        src_dosages = [
            (m.group(1), m.group(2).lower()) for m in _DOSAGE_UNIT_PATTERN.finditer(numeric_src)
        ]
        if src_dosages:
            tgt_numbers = set(_NUMBER_TOKEN_PATTERN.findall(numeric_tgt))
            for amount, _unit in src_dosages:
                if amount not in tgt_numbers:
                    return TranslationValidationResult(
                        is_valid=False,
                        reason=f"dosage_mismatch:{amount}",
                        safe_text=clean_src,
                    )

        # 2. Verify all numeric facts (hours, dates, limits) are preserved
        src_numbers = set(_NUMBER_TOKEN_PATTERN.findall(numeric_src))
        tgt_numbers = set(_NUMBER_TOKEN_PATTERN.findall(numeric_tgt))
        if src_numbers and not src_numbers.issubset(tgt_numbers):
            missing = sorted(src_numbers - tgt_numbers)
            return TranslationValidationResult(
                is_valid=False,
                reason=f"numeric_mismatch:{','.join(missing)}",
                safe_text=clean_src,
            )

        # 3. Verify clinical or policy negations were not inverted/dropped
        src_has_neg = any(neg in clean_src.lower() for neg in _ENGLISH_NEGATIONS)
        if src_has_neg and target_language in _TARGET_NEGATION_MARKERS:
            expected_markers = _TARGET_NEGATION_MARKERS[target_language]
            if not any(marker in clean_tgt.lower() for marker in expected_markers):
                return TranslationValidationResult(
                    is_valid=False,
                    reason="negation_dropped",
                    safe_text=clean_src,
                )

        return TranslationValidationResult(is_valid=True, safe_text=clean_tgt)


class ClinicalInstructionGuard:
    """Enforces rule: never translate clinical instructions without an approved source."""

    @staticmethod
    def assert_not_unapproved_clinical_translation(
        *,
        is_clinical_instruction: bool,
        has_approved_translated_source: bool,
    ) -> None:
        if is_clinical_instruction and not has_approved_translated_source:
            raise ValidationDomainError(
                "Clinical discharge instructions cannot be automatically translated or modified "
                "without a clinician-approved source translation."
            )
