import logging

from openai import AzureOpenAI

from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.translation.base import TranslationProvider, TranslationResult
from app.modules.ai_assistant.translation.languages import LANGUAGE_NAMES

logger = logging.getLogger(__name__)


class AzureOpenAITranslationProvider(TranslationProvider):
    """Azure OpenAI chat deployment used as a translator for patient turns and replies."""

    def __init__(
        self,
        *,
        azure_endpoint: str,
        api_key: str,
        deployment: str,
        api_version: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = AzureOpenAI(
            azure_endpoint=azure_endpoint,
            api_key=api_key,
            api_version=api_version,
            timeout=timeout_seconds,
        )
        self._deployment = deployment

    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        if source_language == target_language:
            return TranslationResult(
                translated_text=text,
                source_language=source_language,
                target_language=target_language,
                provider_name="azure_openai",
                is_machine_translated=False,
            )
        src = LANGUAGE_NAMES.get(source_language, source_language)
        tgt = LANGUAGE_NAMES.get(target_language, target_language)
        system = (
            f"You translate a hospital patient-assistant conversation turn from {src} to {tgt}. "
            "The input may be speech-to-text with misspellings or mixed languages; translate what "
            "the speaker meant. Keep numbers, dates, times, doctor names, department names, "
            "room and floor labels exactly. Add nothing, answer nothing. Output only the "
            "translation."
        )
        try:
            resp = self._client.chat.completions.create(
                model=self._deployment,
                temperature=0,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": text},
                ],
            )
        except Exception as exc:
            logger.warning("Azure translation failed: %s", type(exc).__name__)
            raise ExternalServiceError("Translation service unavailable.") from exc
        translated = (resp.choices[0].message.content or "").strip()
        if not translated:
            raise ExternalServiceError("Azure returned empty translation output.")
        return TranslationResult(
            translated_text=translated,
            source_language=source_language,
            target_language=target_language,
            provider_name="azure_openai",
            is_machine_translated=True,
        )
