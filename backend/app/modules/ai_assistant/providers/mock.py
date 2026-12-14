from typing import Any

from app.modules.ai_assistant.entities import extract_entities_deterministic
from app.modules.ai_assistant.intent import detect_intent_deterministic
from app.modules.ai_assistant.providers.base import (
    LLMMessage,
    LLMProvider,
    LLMStructuredAnalysis,
)


class MockLLMProvider(LLMProvider):
    """Deterministic offline provider for local development and automated tests."""

    def analyze_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict[str, Any],
    ) -> LLMStructuredAnalysis:
        intent = detect_intent_deterministic(user_message)
        entities = extract_entities_deterministic(user_message)
        return LLMStructuredAnalysis(intent=intent, entities=entities)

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
        return draft_reply
