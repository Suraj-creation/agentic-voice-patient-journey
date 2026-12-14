import json
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any

from google import genai
from google.genai import types

from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.entities import extract_entities_deterministic
from app.modules.ai_assistant.intent import detect_intent_deterministic
from app.modules.ai_assistant.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMStructuredAnalysis,
)

logger = logging.getLogger(__name__)


class GeminiLLMProvider(LLMProvider):
    """Google Gemini API provider wrapped with strict timeout and error translation."""

    def __init__(self, *, api_key: str, model_name: str, timeout_seconds: float = 15.0) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    def _call_with_timeout(self, fn, *args, **kwargs):
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(fn, *args, **kwargs)
            try:
                return future.result(timeout=self._timeout_seconds)
            except FuturesTimeoutError as exc:
                raise ExternalServiceError(
                    "Gemini API request timed out; please retry."
                ) from exc
            except Exception as exc:
                logger.warning("Gemini API invocation failed: %s", type(exc).__name__)
                raise ExternalServiceError(
                    "AI language service is temporarily unavailable."
                ) from exc

    def analyze_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict[str, Any],
    ) -> LLMStructuredAnalysis:
        prompt = (
            "Classify the patient message intent and extract entities as JSON.\n"
            f"Context: {json.dumps(context_summary, default=str)}\n"
            f"Message: {user_message}"
        )
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=LLMStructuredAnalysis,
        )
        response = self._call_with_timeout(
            self._client.models.generate_content,
            model=self._model_name,
            contents=prompt,
            config=config,
        )
        raw_text = (response.text or "").strip()
        try:
            return LLMStructuredAnalysis.model_validate_json(raw_text)
        except Exception:
            # Safe deterministic fallback if structured JSON parsing fails
            return LLMStructuredAnalysis(
                intent=detect_intent_deterministic(user_message),
                entities=extract_entities_deterministic(user_message),
            )

    def generate_response(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        language: str,
        context_summary: dict[str, Any],
        tool_results: list[dict[str, Any]],
        draft_reply: str,
    ) -> str:
        history_block = "\n".join(f"{m.role}: {m.content}" for m in history[-6:])
        prompt = (
            f"Target response language: {language}\n"
            f"Recent history:\n{history_block}\n\n"
            f"Verified patient context (JSON): {json.dumps(context_summary, default=str)}\n"
            f"Verified backend tool outputs (JSON): {json.dumps(tool_results, default=str)}\n"
            f"Authoritative baseline summary: {draft_reply}\n\n"
            "Write a clear, empathetic, concise response in the target language using ONLY the "
            "facts from the verified context, tool outputs, and authoritative baseline summary. "
            "Do NOT invent any dates, slots, doctor names, or queue numbers."
        )
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.2,
        )
        response = self._call_with_timeout(
            self._client.models.generate_content,
            model=self._model_name,
            contents=prompt,
            config=config,
        )
        text = (response.text or "").strip()
        return text or draft_reply
