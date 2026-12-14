from app.core.config import get_settings
from app.modules.ai_assistant.providers.base import LLMProvider
from app.modules.ai_assistant.providers.gemini import GeminiLLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider


def get_llm_provider() -> LLMProvider:
    """Return configured LLMProvider implementation ('mock' or 'gemini')."""
    settings = get_settings()
    if settings.LLM_PROVIDER == "gemini":
        return GeminiLLMProvider(
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_CHAT_MODEL,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return MockLLMProvider()
