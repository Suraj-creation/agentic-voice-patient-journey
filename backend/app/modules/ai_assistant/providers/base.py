from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from app.modules.ai_assistant.entities import ExtractedEntities
from app.modules.ai_assistant.intent import AssistantIntent


class LLMMessage(BaseModel):
    role: str
    content: str


class LLMStructuredAnalysis(BaseModel):
    intent: AssistantIntent
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)


class LLMProvider(ABC):
    """Provider abstraction decoupling AI orchestration from concrete LLM vendors."""

    @abstractmethod
    def analyze_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict[str, Any],
    ) -> LLMStructuredAnalysis:
        """Detect user intent and extract validated entities from the turn."""

    @abstractmethod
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
        """Produce a grounded multilingual response using verified tool outputs."""
