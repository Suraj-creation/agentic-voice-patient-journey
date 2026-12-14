from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.voice.base import (
    SpeechToTextProvider,
    TextToSpeechProvider,
)
from app.modules.ai_assistant.voice.providers import (
    AzureOpenAISTTProvider,
    AzureOpenAITTSProvider,
    MockSpeechProvider,
    OpenAISTTProvider,
    OpenAITTSProvider,
)


def get_stt_provider() -> SpeechToTextProvider:
    """Resolve the configured speech-to-text provider cleanly without key leaks."""
    settings = get_settings()
    if settings.VOICE_PROVIDER == "azure_openai":
        if (
            not settings.AZURE_OPENAI_ENDPOINT.strip()
            or not settings.AZURE_OPENAI_API_KEY.strip()
            or not settings.AZURE_OPENAI_STT_DEPLOYMENT.strip()
        ):
            raise ExternalServiceError(
                "Azure OpenAI STT requires AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, "
                "and AZURE_OPENAI_STT_DEPLOYMENT."
            )
        return AzureOpenAISTTProvider(
            endpoint=settings.AZURE_OPENAI_ENDPOINT,
            api_key=settings.AZURE_OPENAI_API_KEY,
            deployment=settings.AZURE_OPENAI_STT_DEPLOYMENT,
            api_version=settings.AZURE_OPENAI_API_VERSION,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    if settings.VOICE_PROVIDER == "openai":
        if not settings.OPENAI_API_KEY.strip():
            raise ExternalServiceError("OpenAI STT requires OPENAI_API_KEY.")
        return OpenAISTTProvider(
            api_key=settings.OPENAI_API_KEY,
            model=settings.OPENAI_STT_MODEL,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return MockSpeechProvider()


def get_tts_provider() -> TextToSpeechProvider:
    """Resolve the configured text-to-speech provider independently of chat deployment."""
    settings = get_settings()
    if settings.VOICE_PROVIDER == "azure_openai":
        if (
            not settings.AZURE_OPENAI_ENDPOINT.strip()
            or not settings.AZURE_OPENAI_API_KEY.strip()
            or not settings.AZURE_OPENAI_TTS_DEPLOYMENT.strip()
        ):
            raise ExternalServiceError(
                "Azure OpenAI TTS requires AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, "
                "and AZURE_OPENAI_TTS_DEPLOYMENT."
            )
        return AzureOpenAITTSProvider(
            endpoint=settings.AZURE_OPENAI_ENDPOINT,
            api_key=settings.AZURE_OPENAI_API_KEY,
            deployment=settings.AZURE_OPENAI_TTS_DEPLOYMENT,
            api_version=settings.AZURE_OPENAI_API_VERSION,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    if settings.VOICE_PROVIDER == "openai":
        if not settings.OPENAI_API_KEY.strip():
            raise ExternalServiceError("OpenAI TTS requires OPENAI_API_KEY.")
        return OpenAITTSProvider(
            api_key=settings.OPENAI_API_KEY,
            model=settings.OPENAI_TTS_MODEL,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
        )
    return MockSpeechProvider()
