from abc import ABC, abstractmethod

from pydantic import BaseModel


class TranslationResult(BaseModel):
    translated_text: str
    source_language: str
    target_language: str
    provider_name: str
    is_machine_translated: bool = True


class TranslationProvider(ABC):
    """Provider abstraction for non-clinical translation (IndicTrans2, Gemini, Mock)."""

    @abstractmethod
    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        """Translate non-clinical informational text between supported languages."""
