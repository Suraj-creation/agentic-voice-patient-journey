"""Voice speech-to-text and text-to-speech abstractions."""

from app.modules.ai_assistant.voice.base import (
    SpeechSynthesisResult,
    SpeechToTextProvider,
    SpeechTranscriptionResult,
    TextToSpeechProvider,
)
from app.modules.ai_assistant.voice.factory import get_stt_provider, get_tts_provider
from app.modules.ai_assistant.voice.providers import (
    AzureOpenAISTTProvider,
    AzureOpenAITTSProvider,
    MockSpeechProvider,
    OpenAISTTProvider,
    OpenAITTSProvider,
)

__all__ = [
    "AzureOpenAISTTProvider",
    "AzureOpenAITTSProvider",
    "MockSpeechProvider",
    "OpenAISTTProvider",
    "OpenAITTSProvider",
    "SpeechSynthesisResult",
    "SpeechToTextProvider",
    "SpeechTranscriptionResult",
    "TextToSpeechProvider",
    "get_stt_provider",
    "get_tts_provider",
]
