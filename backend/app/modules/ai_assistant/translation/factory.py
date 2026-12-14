from app.core.config import get_settings
from app.modules.ai_assistant.translation.base import TranslationProvider
from app.modules.ai_assistant.translation.gemini_translator import GeminiTranslationProvider
from app.modules.ai_assistant.translation.indictrans2 import (
    IndicTrans2HttpProvider,
    IndicTrans2LocalProvider,
)
from app.modules.ai_assistant.translation.mock import MockMultilingualProvider


def get_translation_provider() -> TranslationProvider:
    """Resolve active non-clinical translation provider (Mock, IndicTrans2, or Gemini)."""
    settings = get_settings()
    if settings.TRANSLATION_PROVIDER == "indictrans2_http":
        return IndicTrans2HttpProvider(
            endpoint_url=settings.INDICTRANS2_ENDPOINT_URL,
            model_name=settings.INDICTRANS2_MODEL_NAME,
            timeout_seconds=settings.TRANSLATION_TIMEOUT_SECONDS,
        )
    if settings.TRANSLATION_PROVIDER == "indictrans2_local":
        return IndicTrans2LocalProvider(model_name=settings.INDICTRANS2_MODEL_NAME)
    if settings.TRANSLATION_PROVIDER == "gemini":
        return GeminiTranslationProvider(
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_CHAT_MODEL,
            timeout_seconds=settings.TRANSLATION_TIMEOUT_SECONDS,
        )
    return MockMultilingualProvider()
