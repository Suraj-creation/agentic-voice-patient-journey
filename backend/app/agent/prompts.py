"""Layered system prompt (implementation lives in ai_assistant.prompt_layers, import-cycle free)."""

from app.modules.ai_assistant.prompt_layers import (
    AGENT_SYSTEM_PROMPT,
    CAPABILITIES_LAYER,
    CLINICAL_SAFETY_LAYER,
    IDENTITY_LAYER,
    PERSONA_LAYER,
    PRIVACY_LAYER,
    TOOL_POLICY_LAYER,
    build_planner_system_prompt,
    build_system_prompt,
    patient_context_layer,
)

__all__ = [
    "AGENT_SYSTEM_PROMPT",
    "CAPABILITIES_LAYER",
    "CLINICAL_SAFETY_LAYER",
    "IDENTITY_LAYER",
    "PERSONA_LAYER",
    "PRIVACY_LAYER",
    "TOOL_POLICY_LAYER",
    "build_planner_system_prompt",
    "build_system_prompt",
    "patient_context_layer",
]
