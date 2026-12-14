import base64
import io
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any

from openai import AzureOpenAI, OpenAI, OpenAIError

from app.core.exceptions import ExternalServiceError, ValidationDomainError
from app.modules.ai_assistant.intent import detect_language
from app.modules.ai_assistant.translation.languages import normalize_language_code
from app.modules.ai_assistant.voice.base import (
    SpeechSynthesisResult,
    SpeechToTextProvider,
    SpeechTranscriptionResult,
    TextToSpeechProvider,
)

logger = logging.getLogger("app.modules.ai_assistant.voice")

ALLOWED_AUDIO_MIME_TYPES = {
    "audio/webm",
    "audio/wav",
    "audio/wave",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp3",
    "audio/ogg",
    "audio/mp4",
    "application/json",
}
_MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB
_MIN_AUDIO_BYTES = 8
_LOW_CONFIDENCE_THRESHOLD = 0.6


def decode_and_validate_audio(audio_base64: str, mime_type: str) -> tuple[bytes, str]:
    """Decode base64 audio payload cleanly and validate MIME & size limits."""
    clean_mime = mime_type.split(";")[0].strip().lower()
    if clean_mime not in ALLOWED_AUDIO_MIME_TYPES:
        raise ValidationDomainError(f"Unsupported audio format: '{clean_mime}'.")

    raw_b64 = audio_base64.strip()
    if "," in raw_b64 and raw_b64.startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]

    try:
        audio_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise ValidationDomainError("Invalid base64 audio payload.") from exc

    if len(audio_bytes) < _MIN_AUDIO_BYTES:
        raise ValidationDomainError("Audio recording is too short or empty.")
    if len(audio_bytes) > _MAX_AUDIO_BYTES:
        raise ValidationDomainError("Audio recording exceeds 5 MB maximum size.")
    return audio_bytes, clean_mime


def _is_unclear_transcript(text: str, confidence: float) -> bool:
    clean = text.strip()
    if not clean or confidence < _LOW_CONFIDENCE_THRESHOLD:
        return True
    lower = clean.lower()
    return any(tok in lower for tok in ("[inaudible]", "[unclear]", "???"))


class MockSpeechProvider(SpeechToTextProvider, TextToSpeechProvider):
    """Offline deterministic STT/TTS provider for local testing without external quotas."""

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        filename: str = "recording.webm",
        language_hint: str | None = None,
    ) -> SpeechTranscriptionResult:
        if len(audio_bytes) < _MIN_AUDIO_BYTES:
            raise ValidationDomainError("Audio recording is empty.")

        hint = normalize_language_code(language_hint) if language_hint else "en"
        stripped = audio_bytes.lstrip()
        if stripped.startswith(b"{"):
            try:
                payload = json.loads(audio_bytes.decode("utf-8"))
                transcript = str(payload.get("transcript", "")).strip()
                conf = float(payload.get("confidence", 0.95))
                conf = max(0.0, min(1.0, conf))
                lang = normalize_language_code(
                    payload.get("language") or (detect_language(transcript) if transcript else hint)
                )
                return SpeechTranscriptionResult(
                    text=transcript,
                    detected_language=lang,
                    confidence=conf,
                    provider_name="mock_stt",
                    needs_clarification=_is_unclear_transcript(transcript, conf),
                )
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                raise ValidationDomainError("Malformed JSON mock audio envelope.") from exc

        # Raw binary audio received while mock STT is active -> request clarification safely.
        return SpeechTranscriptionResult(
            text="",
            detected_language=hint,
            confidence=0.0,
            provider_name="mock_stt",
            needs_clarification=True,
        )

    def synthesize(
        self,
        *,
        text: str,
        language: str = "en",
        voice: str | None = None,
    ) -> SpeechSynthesisResult:
        payload = json.dumps(
            {
                "mock_tts": True,
                "text": text,
                "language": normalize_language_code(language),
                "voice": voice or "default",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        return SpeechSynthesisResult(
            audio_base64=base64.b64encode(payload).decode("ascii"),
            content_type="application/json",
            language=normalize_language_code(language),
            provider_name="mock_tts",
            duration_estimate_ms=max(400, len(text) * 45),
        )


class _OpenAIFamilySTTProvider(SpeechToTextProvider):
    """Shared transcription logic for Azure OpenAI & OpenAI audio endpoints."""

    def __init__(
        self,
        *,
        client: Any,
        model_or_deployment: str,
        provider_name: str,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = client
        self._model = model_or_deployment
        self._provider_name = provider_name
        self._timeout_seconds = timeout_seconds

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        filename: str = "recording.webm",
        language_hint: str | None = None,
    ) -> SpeechTranscriptionResult:
        if len(audio_bytes) < _MIN_AUDIO_BYTES:
            raise ValidationDomainError("Audio recording is empty.")

        def _invoke() -> Any:
            buf = io.BytesIO(audio_bytes)
            buf.name = filename
            kwargs: dict[str, Any] = {
                "model": self._model,
                "file": (filename, buf, mime_type),
            }
            if language_hint:
                kwargs["language"] = normalize_language_code(language_hint)
            return self._client.audio.transcriptions.create(**kwargs)

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(_invoke)
                resp = future.result(timeout=self._timeout_seconds)
        except FuturesTimeoutError as exc:
            logger.warning("%s STT timed out.", self._provider_name)
            raise ExternalServiceError("Speech transcription timed out.") from exc
        except OpenAIError as exc:
            logger.warning("%s STT error: %s", self._provider_name, type(exc).__name__)
            raise ExternalServiceError("Speech transcription service failed.") from exc

        text = str(getattr(resp, "text", "") or "").strip()
        raw_lang = getattr(resp, "language", None) or (
            detect_language(text) if text else (language_hint or "en")
        )
        lang = normalize_language_code(str(raw_lang))
        confidence = 0.9 if text else 0.0
        return SpeechTranscriptionResult(
            text=text,
            detected_language=lang,
            confidence=confidence,
            provider_name=self._provider_name,
            needs_clarification=_is_unclear_transcript(text, confidence),
        )


class AzureOpenAISTTProvider(_OpenAIFamilySTTProvider):
    """Azure OpenAI dedicated Whisper/audio transcription deployment client."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        deployment: str,
        api_version: str = "2025-04-01-preview",
        timeout_seconds: float = 15.0,
        client: Any | None = None,
    ) -> None:
        if not deployment.strip():
            raise ExternalServiceError(
                "AZURE_OPENAI_STT_DEPLOYMENT is not configured for speech-to-text."
            )
        resolved_client = client or AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
            timeout=timeout_seconds,
        )
        super().__init__(
            client=resolved_client,
            model_or_deployment=deployment,
            provider_name="azure_openai_stt",
            timeout_seconds=timeout_seconds,
        )


class OpenAISTTProvider(_OpenAIFamilySTTProvider):
    """OpenAI audio transcription client (e.g., whisper-1)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "whisper-1",
        timeout_seconds: float = 15.0,
        client: Any | None = None,
    ) -> None:
        resolved_client = client or OpenAI(api_key=api_key, timeout=timeout_seconds)
        super().__init__(
            client=resolved_client,
            model_or_deployment=model,
            provider_name="openai_stt",
            timeout_seconds=timeout_seconds,
        )


class _OpenAIFamilyTTSProvider(TextToSpeechProvider):
    """Shared speech synthesis logic for Azure OpenAI & OpenAI TTS deployments."""

    def __init__(
        self,
        *,
        client: Any,
        model_or_deployment: str,
        provider_name: str,
        default_voice: str = "alloy",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = client
        self._model = model_or_deployment
        self._provider_name = provider_name
        self._default_voice = default_voice
        self._timeout_seconds = timeout_seconds

    def synthesize(
        self,
        *,
        text: str,
        language: str = "en",
        voice: str | None = None,
    ) -> SpeechSynthesisResult:
        clean = text.strip()
        if not clean:
            raise ValidationDomainError("Text to synthesize cannot be empty.")

        chosen_voice = voice or self._default_voice
        normalized_lang = normalize_language_code(language)

        def _invoke() -> Any:
            return self._client.audio.speech.create(
                model=self._model,
                voice=chosen_voice,
                input=clean[:4000],
                response_format="mp3",
            )

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(_invoke)
                resp = future.result(timeout=self._timeout_seconds)
        except FuturesTimeoutError as exc:
            logger.warning("%s TTS timed out.", self._provider_name)
            raise ExternalServiceError("Speech synthesis timed out.") from exc
        except OpenAIError as exc:
            logger.warning("%s TTS error: %s", self._provider_name, type(exc).__name__)
            raise ExternalServiceError("Speech synthesis service failed.") from exc

        audio_bytes = resp.read() if hasattr(resp, "read") else getattr(resp, "content", b"")
        if not audio_bytes:
            raise ExternalServiceError("Speech synthesis returned empty audio.")

        return SpeechSynthesisResult(
            audio_base64=base64.b64encode(audio_bytes).decode("ascii"),
            content_type="audio/mpeg",
            language=normalized_lang,
            provider_name=self._provider_name,
            duration_estimate_ms=max(400, len(clean) * 45),
        )


class AzureOpenAITTSProvider(_OpenAIFamilyTTSProvider):
    """Azure OpenAI dedicated text-to-speech deployment client."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        deployment: str,
        api_version: str = "2025-04-01-preview",
        timeout_seconds: float = 15.0,
        client: Any | None = None,
    ) -> None:
        if not deployment.strip():
            raise ExternalServiceError(
                "AZURE_OPENAI_TTS_DEPLOYMENT is not configured for text-to-speech."
            )
        resolved_client = client or AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
            timeout=timeout_seconds,
        )
        super().__init__(
            client=resolved_client,
            model_or_deployment=deployment,
            provider_name="azure_openai_tts",
            timeout_seconds=timeout_seconds,
        )


class OpenAITTSProvider(_OpenAIFamilyTTSProvider):
    """OpenAI text-to-speech client (e.g., gpt-4o-mini-tts / tts-1)."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4o-mini-tts",
        timeout_seconds: float = 15.0,
        client: Any | None = None,
    ) -> None:
        resolved_client = client or OpenAI(api_key=api_key, timeout=timeout_seconds)
        super().__init__(
            client=resolved_client,
            model_or_deployment=model,
            provider_name="openai_tts",
            timeout_seconds=timeout_seconds,
        )
