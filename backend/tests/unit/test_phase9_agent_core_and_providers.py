from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.agent.intent import AgentIntent, detect_agent_intent
from app.agent.planner import AgentPlanner
from app.agent.policies import ActionRiskTier, ToolPermissionPolicy
from app.agent.state import create_initial_agent_state
from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError, ForbiddenError
from app.core.logging import redact_sensitive_value
from app.modules.ai_assistant.providers.azure_openai import (
    AzureOpenAILLMProvider,
    OpenAILLMProvider,
)
from app.modules.ai_assistant.providers.factory import get_llm_provider
from app.modules.auth.models import User, UserRole


def test_azure_openai_and_openai_config_validation_and_redaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="test", LLM_PROVIDER="azure_openai", AZURE_OPENAI_API_KEY="")

    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="test", LLM_PROVIDER="openai", OPENAI_API_KEY="")

    monkeypatch.setenv("LLM_PROVIDER", "azure_openai")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example-resource.openai.azure.com/")
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-azure-key-do-not-log")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini")
    monkeypatch.setenv("AZURE_OPENAI_API_VERSION", "2025-04-01-preview")
    get_settings.cache_clear()
    try:
        provider = get_llm_provider()
        assert isinstance(provider, AzureOpenAILLMProvider)
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-backup-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    get_settings.cache_clear()
    try:
        backup = get_llm_provider()
        assert isinstance(backup, OpenAILLMProvider)
    finally:
        get_settings.cache_clear()

    redacted = redact_sensitive_value(
        {
            "azure_openai_api_key": "secret-azure-key",
            "openai_api_key": "secret-openai-key",
        }
    )
    assert redacted["azure_openai_api_key"] == "[REDACTED]"
    assert redacted["openai_api_key"] == "[REDACTED]"


def test_azure_openai_structured_tool_calling_and_timeout_error() -> None:
    fake_tool_call = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(
            name="search_doctors",
            arguments='{"specialisation": "Cardiology"}',
        ),
    )
    fake_completion = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(tool_calls=[fake_tool_call], content=None)
            )
        ]
    )

    class _FakeCompletions:
        def create(self, **kwargs):
            self.last_kwargs = kwargs
            return fake_completion

    completions_obj = _FakeCompletions()
    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=completions_obj))

    provider = AzureOpenAILLMProvider(
        azure_endpoint="https://example.openai.azure.com/",
        api_key="synthetic-key",
        deployment="gpt-4.1-mini",
        api_version="2025-04-01-preview",
        client=fake_client,  # type: ignore[arg-type]
    )

    decision = provider.plan_next_step(
        system_prompt="Plan carefully",
        messages=[{"role": "user", "content": "Find a cardiologist"}],
        tools=[{"type": "function", "function": {"name": "search_doctors", "parameters": {}}}],
        language="en",
    )
    assert decision.is_final is False
    assert len(decision.tool_calls) == 1
    assert decision.tool_calls[0].name == "search_doctors"
    assert decision.tool_calls[0].arguments == {"specialisation": "Cardiology"}

    class _ErrorCompletions:
        def create(self, **_kwargs):
            raise RuntimeError("Simulated Azure outage")

    err_client = SimpleNamespace(chat=SimpleNamespace(completions=_ErrorCompletions()))
    err_provider = OpenAILLMProvider(
        api_key="synthetic-key",
        model_name="gpt-4o-mini",
        client=err_client,  # type: ignore[arg-type]
    )
    with pytest.raises(ExternalServiceError):
        err_provider.plan_next_step(
            system_prompt="Plan",
            messages=[{"role": "user", "content": "Hi"}],
            tools=[],
            language="en",
        )


def test_agent_core_intents_policies_state_and_bounded_planner() -> None:
    assert (
        detect_agent_intent("Book an appointment with Dr. Sharma on 18 December at 11 AM")
        == AgentIntent.BOOK_APPOINTMENT
    )
    assert (
        detect_agent_intent("Please reschedule my appointment to tomorrow")
        == AgentIntent.RESCHEDULE_APPOINTMENT
    )
    assert detect_agent_intent("Cancel my appointment") == AgentIntent.CANCEL_APPOINTMENT

    # Confirmation classifier accepts explicit phrases & rejects ambiguous/availability questions
    assert ToolPermissionPolicy.classify_confirmation_reply("Yes, book it.") == "confirm"
    assert ToolPermissionPolicy.classify_confirmation_reply("Confirm the appointment") == "confirm"
    assert ToolPermissionPolicy.classify_confirmation_reply("हाँ") == "confirm"
    assert ToolPermissionPolicy.classify_confirmation_reply("No, cancel") == "reject"
    assert (
        ToolPermissionPolicy.classify_confirmation_reply("What times are available instead?")
        == "ambiguous"
    )
    assert ToolPermissionPolicy.classify_confirmation_reply("Tell me about parking") == "ambiguous"

    patient_user = User(
        id=uuid4(),
        email="pat@example.com",
        password_hash="x",
        full_name="Pat",
        role=UserRole.PATIENT,
    )
    with pytest.raises(ForbiddenError):
        ToolPermissionPolicy.authorize(
            actor=patient_user,
            risk_tier=ActionRiskTier.STAFF_ONLY,
            allowed_roles=(UserRole.PATIENT, UserRole.DOCTOR),
        )
    with pytest.raises(ForbiddenError):
        ToolPermissionPolicy.authorize(
            actor=patient_user,
            risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
            allowed_roles=(UserRole.PATIENT,),
            explicit_approval_granted=False,
        )
    ToolPermissionPolicy.authorize(
        actor=patient_user,
        risk_tier=ActionRiskTier.CONFIRMATION_REQUIRED,
        allowed_roles=(UserRole.PATIENT,),
        explicit_approval_granted=True,
    )

    state = create_initial_agent_state(
        user_id=patient_user.id,
        patient_id=uuid4(),
        conversation_id=uuid4(),
        journey_id=None,
        current_journey_stage="ENQUIRY",
        conversation_language="en",
        user_input="Find a cardiologist",
        normalized_english_input="Find a cardiologist",
        max_steps=6,
    )
    plan = AgentPlanner.build_subtask_plan(AgentIntent.BOOK_APPOINTMENT)
    assert plan[0] == "identify_doctor"
    assert plan[-1] == "await_human_confirmation"

    assert (
        AgentPlanner.is_duplicate_tool_call(
            executed_tools=[{"tool_name": "search_doctors", "arguments": {"name": "Sharma"}}],
            tool_name="search_doctors",
            arguments={"name": "Sharma"},
        )
        is True
    )
    state["step_count"] = state["max_steps"]
    from app.modules.ai_assistant.providers.mock import MockLLMProvider

    bounded = AgentPlanner.plan_step(state=state, llm_provider=MockLLMProvider(), tool_schemas=[])
    assert bounded.is_final is True
    assert "maximum planning steps" in (bounded.reply_text or "").lower()
