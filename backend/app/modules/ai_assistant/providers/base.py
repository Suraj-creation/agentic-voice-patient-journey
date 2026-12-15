from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from app.modules.ai_assistant.entities import ExtractedEntities
from app.modules.ai_assistant.intent import AssistantIntent


class LLMToolCall(BaseModel):
    """Structured tool invocation requested by an LLM planner step."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMPlanDecision(BaseModel):
    """Result of a single agent planning step (either tool calls or final reply)."""

    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    reply_text: str | None = None
    is_final: bool = True


class LLMMessage(BaseModel):
    role: str
    content: str


class LLMStructuredAnalysis(BaseModel):
    intent: AssistantIntent
    entities: ExtractedEntities = Field(default_factory=ExtractedEntities)


class TurnClassification(BaseModel):
    """Intent chosen directly from the AgentIntent list, plus entities for the turn."""

    intent: str
    entities: dict[str, Any] = Field(default_factory=dict)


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

    def classify_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict[str, Any],
        active_flow: str | None = None,
    ) -> TurnClassification | None:
        """Pick an AgentIntent value from the enumerated list. None means: use the rules."""
        del system_prompt, history, user_message, context_summary, active_flow
        return None

    def answer_question(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        question: str,
        knowledge_text: str,
        language: str,
        context_summary: dict[str, Any],
    ) -> str | None:
        """Short spoken answer grounded in knowledge_text. None means: use the fallback."""
        del system_prompt, history, question, knowledge_text, language, context_summary
        return None

    def plan_next_step(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        language: str,
    ) -> LLMPlanDecision:
        """Select next structured tool call(s) or emit a final reply (default: finish turn)."""
        del system_prompt, messages, tools, language
        return LLMPlanDecision(tool_calls=[], reply_text=None, is_final=True)
