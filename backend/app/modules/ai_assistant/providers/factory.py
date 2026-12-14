from app.core.config import get_settings
from app.modules.ai_assistant.providers.azure_openai import (
    AzureOpenAILLMProvider,
    OpenAILLMProvider,
)
from app.modules.ai_assistant.providers.base import LLMProvider
from app.modules.ai_assistant.providers.gemini import GeminiLLMProvider
from app.modules.ai_assistant.providers.mock import MockLLMProvider


def get_llm_provider() -> LLMProvider:
    """Return configured LLMProvider ('azure_openai', 'openai', 'gemini', or 'mock')."""
    settings = get_settings()
    if settings.LLM_PROVIDER == "azure_openai":
        return AzureOpenAILLMProvider(
            azure_endpoint=settings.AZURE_OPENAI_ENDPOINT,
            api_key=settings.AZURE_OPENAI_API_KEY,
            deployment=settings.AZURE_OPENAI_DEPLOYMENT,
            api_version=settings.AZURE_OPENAI_API_VERSION,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    if settings.LLM_PROVIDER == "openai":
        return OpenAILLMProvider(
            api_key=settings.OPENAI_API_KEY,
            model_name=settings.OPENAI_MODEL,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    if settings.LLM_PROVIDER == "gemini":
        return GeminiLLMProvider(
            api_key=settings.GEMINI_API_KEY,
            model_name=settings.GEMINI_CHAT_MODEL,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return MockLLMProvider()
