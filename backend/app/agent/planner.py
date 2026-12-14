import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.agent.intent import AgentIntent
from app.agent.prompts import build_planner_system_prompt
from app.agent.state import AgentState
from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.providers.base import LLMPlanDecision, LLMProvider


class AgentPlanner:
    """Breaks patient requests into bounded subtasks and selects next tool invocations."""

    @staticmethod
    def build_subtask_plan(intent: AgentIntent) -> list[str]:
        """Return ordered subtask checklist for the detected patient goal."""
        plans: dict[AgentIntent, list[str]] = {
            AgentIntent.FIND_DOCTOR: ["search_doctors", "summarize_results"],
            AgentIntent.BOOK_APPOINTMENT: [
                "identify_doctor",
                "resolve_date_time_ist",
                "check_available_slots",
                "create_pending_booking",
                "await_human_confirmation",
            ],
            AgentIntent.RESCHEDULE_APPOINTMENT: [
                "fetch_patient_appointments",
                "check_available_slots",
                "create_pending_reschedule",
                "await_human_confirmation",
            ],
            AgentIntent.CANCEL_APPOINTMENT: [
                "fetch_patient_appointments",
                "create_pending_cancellation",
                "await_human_confirmation",
            ],
            AgentIntent.CHECK_APPOINTMENT_STATUS: ["get_patient_appointments"],
            AgentIntent.COMPLETE_REGISTRATION: ["get_registration_status"],
            AgentIntent.SUBMIT_REGISTRATION: [
                "get_registration_status",
                "create_pending_registration",
                "await_human_confirmation",
            ],
            AgentIntent.CHECK_IN_VISIT: [
                "verify_registration_policy",
                "fetch_patient_appointments",
                "create_pending_checkin",
                "await_human_confirmation",
            ],
            AgentIntent.CHECK_QUEUE_POSITION: ["get_queue_position", "get_estimated_wait_time"],
            AgentIntent.RETRIEVE_HOSPITAL_INFO: ["search_hospital_faq"],
            AgentIntent.EXPLAIN_DISCHARGE: ["retrieve_approved_discharge_instructions"],
            AgentIntent.SCHEDULE_FOLLOWUP: ["get_followup_schedule"],
            AgentIntent.UPDATE_PROFILE: [
                "extract_profile_updates",
                "await_human_confirmation",
            ],
            AgentIntent.CHECK_NOTIFICATIONS: ["get_patient_notifications"],
        }
        return list(plans.get(intent, ["respond"]))

    @staticmethod
    def is_duplicate_tool_call(
        *,
        executed_tools: list[dict[str, Any]],
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """Prevent infinite loops by blocking identical back-to-back tool calls."""
        if not executed_tools:
            return False
        last = executed_tools[-1]
        return (
            last.get("tool_name") == tool_name
            and json.dumps(last.get("arguments", {}), sort_keys=True, default=str)
            == json.dumps(arguments, sort_keys=True, default=str)
        )

    @staticmethod
    def plan_step(
        *,
        state: AgentState,
        llm_provider: LLMProvider,
        tool_schemas: list[dict[str, Any]],
        timezone_name: str = "Asia/Kolkata",
    ) -> LLMPlanDecision:
        """Invoke the LLM planner within step limits and return a structured decision."""
        if state["step_count"] >= state["max_steps"]:
            return LLMPlanDecision(
                tool_calls=[],
                reply_text=(
                    "I reached the maximum planning steps for this turn. "
                    "Please clarify your request or select an option."
                ),
                is_final=True,
            )

        now_ist = datetime.now(ZoneInfo(timezone_name)).isoformat()
        sys_prompt = build_planner_system_prompt(
            current_ist_iso=now_ist,
            current_stage=state.get("current_journey_stage"),
        )
        planner_messages: list[dict[str, Any]] = [
            {"role": "user", "content": state["normalized_english_input"]},
        ]
        if state["tool_results"]:
            planner_messages.append(
                {
                    "role": "assistant",
                    "content": (
                        "Observed backend tool outputs so far: "
                        f"{json.dumps(state['tool_results'], default=str)}"
                    ),
                }
            )

        try:
            decision = llm_provider.plan_next_step(
                system_prompt=sys_prompt,
                messages=planner_messages,
                tools=tool_schemas,
                language=state["conversation_language"],
            )
        except ExternalServiceError:
            return LLMPlanDecision(tool_calls=[], reply_text=None, is_final=True)

        filtered_calls = [
            call
            for call in decision.tool_calls
            if not AgentPlanner.is_duplicate_tool_call(
                executed_tools=state["executed_tools"],
                tool_name=call.name,
                arguments=call.arguments,
            )
        ]
        if decision.tool_calls and not filtered_calls:
            return LLMPlanDecision(tool_calls=[], reply_text=decision.reply_text, is_final=True)
        return LLMPlanDecision(
            tool_calls=filtered_calls,
            reply_text=decision.reply_text,
            is_final=decision.is_final or not filtered_calls,
        )
