"""Azure OpenAI GA Realtime: server-side minting of short-lived browser (WebRTC) secrets.

The realtime model is voice I/O only. The LangGraph agent stays the single decision maker:
the model relays the patient's exact words to `patient_agent_turn` and reads the agent's reply.
The API key never leaves the server; the browser only gets a short-lived client secret.
"""

from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError

# Verified live on this Azure resource: "gpt-4o-mini-transcribe" is accepted at session creation
# but every transcription then fails with DeploymentNotFound; "whisper-1" works. Logprobs are only
# produced by the gpt-4o transcribe models, so the `include` option is not requested.
REALTIME_TRANSCRIPTION_MODEL = "whisper-1"
REALTIME_VOICE = "alloy"

REALTIME_INSTRUCTIONS = (
    "You are only the voice channel of a hospital patient assistant. "
    "For every patient utterance, call the patient_agent_turn tool with the patient's exact "
    "words, unchanged and untranslated. Never answer, advise, diagnose, book, confirm or decide "
    "anything yourself. When the tool returns the hospital agent's reply, read that reply to "
    "the patient exactly, word for word, and add nothing. Keep every question in a single "
    "utterance together. Preserve room codes, times and document names. Download controls "
    "are in chat. Never claim to have downloaded or sent a file."
)

PATIENT_AGENT_TURN_TOOL: dict[str, Any] = {
    "type": "function",
    "name": "patient_agent_turn",
    "description": (
        "Send the patient's exact words to the hospital agent and get its reply. "
        "Call this for every patient utterance."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "utterance": {
                "type": "string",
                "description": "The patient's exact words, verbatim.",
            }
        },
        "required": ["utterance"],
    },
}


def build_realtime_session(settings: Settings) -> dict[str, Any]:
    """Server-side session config; the browser cannot change instructions, tools or model."""
    return {
        "type": "realtime",
        "model": settings.AZURE_OPENAI_REALTIME_DEPLOYMENT,
        "instructions": REALTIME_INSTRUCTIONS,
        "tools": [PATIENT_AGENT_TURN_TOOL],
        "tool_choice": "required",
        "audio": {
            "input": {
                "transcription": {"model": REALTIME_TRANSCRIPTION_MODEL},
                # A sentence boundary alone cannot end a compound question.
                # Allow a pause between clauses before committing the audio.
                "turn_detection": {
                    "type": "server_vad",
                    "prefix_padding_ms": 300,
                    "silence_duration_ms": 1500,
                    "create_response": True,
                    "interrupt_response": True,
                },
            },
            "output": {"voice": REALTIME_VOICE},
        },
    }


def realtime_base_url(settings: Settings) -> str:
    return f"{settings.AZURE_OPENAI_ENDPOINT.rstrip('/')}/openai/v1/realtime"


def mint_realtime_client_secret(settings: Settings) -> dict[str, Any]:
    """Create an ephemeral client secret. Never log the returned value."""
    if not settings.AZURE_OPENAI_ENDPOINT.strip() or not settings.AZURE_OPENAI_API_KEY.strip():
        raise ExternalServiceError("Realtime voice is not configured on this server.")
    try:
        response = httpx.post(
            f"{realtime_base_url(settings)}/client_secrets",
            headers={"api-key": settings.AZURE_OPENAI_API_KEY},
            json={"session": build_realtime_session(settings)},
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise ExternalServiceError("Realtime voice service is unreachable.") from exc
    if response.status_code >= 400:
        # Status only: the upstream body can echo request details.
        raise ExternalServiceError(
            f"Realtime voice service rejected the session (HTTP {response.status_code})."
        )
    body = response.json()
    if not body.get("value") or "expires_at" not in body:
        raise ExternalServiceError("Realtime voice service returned an unexpected response.")
    return body
