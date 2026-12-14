import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from google import genai
from google.genai import types

from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.translation.base import TranslationProvider, TranslationResult
from app.modules.ai_assistant.translation.languages import LANGUAGE_NAMES

logger = logging.getLogger(__name__)


class GeminiTranslationProvider(TranslationProvider):
    """Gemini-backed translation provider for non-clinical hospital queries and FAQs."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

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
                provider_name="gemini",
                is_machine_translated=False,
            )

        src_name = LANGUAGE_NAMES.get(source_language, source_language)
        tgt_name = LANGUAGE_NAMES.get(target_language, target_language)
        prompt = (
            f"Translate the hospital administrative message from {src_name} to {tgt_name}. "
            "Preserve all numbers, times, floor names, department names, and source citations "
            "exactly without altering facts. Output ONLY the translated text.\n\n"
            f"{text}"
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                self._client.models.generate_content,
                model=self._model_name,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0),
            )
            try:
                response = future.result(timeout=self._timeout_seconds)
            except FuturesTimeoutError as exc:
                raise ExternalServiceError("Translation request timed out.") from exc
            except Exception as exc:
                logger.warning("Gemini translation failed: %s", type(exc).__name__)
                raise ExternalServiceError("Translation service unavailable.") from exc

        translated = (response.text or "").strip()
        if not translated:
            raise ExternalServiceError("Gemini returned empty translation output.")
        return TranslationResult(
            translated_text=translated,
            source_language=source_language,
            target_language=target_language,
            provider_name="gemini",
            is_machine_translated=True,
        )
