from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class SpeechTranscriptionResult(BaseModel):
    """Normalized speech-to-text output with language & confidence signals."""

    text: str
    detected_language: str = "en"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    provider_name: str
    needs_clarification: bool = False


class SpeechSynthesisResult(BaseModel):
    """Normalized text-to-speech audio payload."""

    audio_base64: str
    content_type: str = "audio/mpeg"
    language: str = "en"
    provider_name: str
    duration_estimate_ms: int | None = None


class SpeechToTextProvider(ABC):
    """Abstract STT interface decoupling audio transcription from chat deployments."""

    @abstractmethod
    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        filename: str = "recording.webm",
        language_hint: str | None = None,
    ) -> SpeechTranscriptionResult:
        """Transcribe raw audio bytes into text and confidence metadata."""


class TextToSpeechProvider(ABC):
    """Abstract TTS interface decoupling speech synthesis from chat deployments."""

    @abstractmethod
    def synthesize(
        self,
        *,
        text: str,
        language: str = "en",
        voice: str | None = None,
    ) -> SpeechSynthesisResult:
        """Synthesize assistant response text into playable audio."""
