import json
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any

from openai import AzureOpenAI, OpenAI

from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.entities import extract_entities_deterministic
from app.modules.ai_assistant.intent import detect_intent_deterministic
from app.modules.ai_assistant.providers.base import (
    LLMMessage,
    LLMPlanDecision,
    LLMProvider,
    LLMStructuredAnalysis,
    LLMToolCall,
)

logger = logging.getLogger(__name__)


class _OpenAIFamilyLLMProvider(LLMProvider):
    """Shared implementation for Azure OpenAI and OpenAI Chat Completions + tool calling."""

    def __init__(
        self,
        *,
        client: AzureOpenAI | OpenAI,
        model_or_deployment: str,
        timeout_seconds: float = 15.0,
        provider_label: str = "openai",
    ) -> None:
        self._client = client
        self._model = model_or_deployment
        self._timeout_seconds = timeout_seconds
        self._provider_label = provider_label

    def _call_with_timeout(self, **kwargs: Any) -> Any:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self._client.chat.completions.create, **kwargs)
            try:
                return future.result(timeout=self._timeout_seconds)
            except FuturesTimeoutError as exc:
                raise ExternalServiceError(
                    f"{self._provider_label} request timed out; please retry."
                ) from exc
            except Exception as exc:
                logger.warning(
                    "%s API invocation failed: %s",
                    self._provider_label,
                    type(exc).__name__,
                )
                raise ExternalServiceError(
                    "AI language service is temporarily unavailable."
                ) from exc

    @staticmethod
    def _map_history(
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_prompt: str,
    ) -> list[dict[str, Any]]:
        msgs: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for item in history[-8:]:
            role = "assistant" if item.role == "assistant" else "user"
            msgs.append({"role": role, "content": item.content})
        msgs.append({"role": "user", "content": user_prompt})
        return msgs

    def analyze_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict[str, Any],
    ) -> LLMStructuredAnalysis:
        prompt = (
            "Classify the patient message intent and extract entities as valid JSON matching "
            '{"intent": "<AssistantIntent value>", "entities": {"detected_language": '
            '"en|hi|kn|bn", '
            '"department_or_specialisation": null|str, "doctor_name": null|str, '
            '"preferred_date": null|"YYYY-MM-DD", "preferred_time": null|"HH:MM", '
            '"slot_index": null|int, "reason_for_visit": null|str}}.\n'
            f"Context: {json.dumps(context_summary, default=str)}\n"
            f"Message: {user_message}"
        )
        completion = self._call_with_timeout(
            model=self._model,
            messages=self._map_history(
                system_prompt=system_prompt, history=history, user_prompt=prompt
            ),
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        raw_text = (completion.choices[0].message.content or "").strip()
        try:
            return LLMStructuredAnalysis.model_validate_json(raw_text)
        except Exception:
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
        prompt = (
            f"Target response language: {language}\n"
            f"Verified patient context (JSON): {json.dumps(context_summary, default=str)}\n"
            f"Verified backend tool outputs (JSON): {json.dumps(tool_results, default=str)}\n"
            f"Authoritative baseline summary: {draft_reply}\n\n"
            "Write a clear, empathetic, concise response in the target language using ONLY the "
            "facts from the verified context, tool outputs, and authoritative baseline summary. "
            "Do NOT invent any dates, slots, doctor names, wait times, or queue numbers."
        )
        completion = self._call_with_timeout(
            model=self._model,
            messages=self._map_history(
                system_prompt=system_prompt, history=history, user_prompt=prompt
            ),
            temperature=0.2,
        )
        text = (completion.choices[0].message.content or "").strip()
        return text or draft_reply

    def plan_next_step(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        language: str,
    ) -> LLMPlanDecision:
        """Run one OpenAI/Azure structured tool-calling step for the LangGraph planner."""
        chat_messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": f"{system_prompt}\nRespond to the patient in language code: {language}.",
            },
            *messages,
        ]
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": chat_messages,
            "temperature": 0.0,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        completion = self._call_with_timeout(**kwargs)
        choice_msg = completion.choices[0].message
        raw_calls = getattr(choice_msg, "tool_calls", None) or []

        parsed_calls: list[LLMToolCall] = []
        for call in raw_calls:
            fn = getattr(call, "function", None)
            if fn is None:
                continue
            try:
                args = json.loads(fn.arguments or "{}")
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}
            parsed_calls.append(
                LLMToolCall(
                    id=str(getattr(call, "id", fn.name)),
                    name=str(fn.name),
                    arguments=args,
                )
            )

        if parsed_calls:
            return LLMPlanDecision(tool_calls=parsed_calls, reply_text=None, is_final=False)

        reply = (getattr(choice_msg, "content", None) or "").strip()
        return LLMPlanDecision(tool_calls=[], reply_text=reply or None, is_final=True)


class AzureOpenAILLMProvider(_OpenAIFamilyLLMProvider):
    """Azure OpenAI provider targeting configured deployment (e.g., gpt-4.1-mini)."""

    def __init__(
        self,
        *,
        azure_endpoint: str,
        api_key: str,
        deployment: str,
        api_version: str = "2025-04-01-preview",
        timeout_seconds: float = 15.0,
        client: AzureOpenAI | None = None,
    ) -> None:
        azure_client = client or AzureOpenAI(
            azure_endpoint=azure_endpoint,
            api_key=api_key,
            api_version=api_version,
            timeout=timeout_seconds,
        )
        super().__init__(
            client=azure_client,
            model_or_deployment=deployment,
            timeout_seconds=timeout_seconds,
            provider_label="Azure OpenAI",
        )


class OpenAILLMProvider(_OpenAIFamilyLLMProvider):
    """Standard OpenAI API backup provider (e.g., gpt-4o-mini)."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gpt-4o-mini",
        timeout_seconds: float = 15.0,
        client: OpenAI | None = None,
    ) -> None:
        openai_client = client or OpenAI(api_key=api_key, timeout=timeout_seconds)
        super().__init__(
            client=openai_client,
            model_or_deployment=model_name,
            timeout_seconds=timeout_seconds,
            provider_label="OpenAI",
        )
