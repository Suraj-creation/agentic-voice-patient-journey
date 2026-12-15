from app.agent.graph import respond_node
from app.agent.intent import AgentIntent


class _RewritingProvider:
    """Stands in for a live LLM that would paraphrase (and possibly alter) the draft."""

    def generate_response(self, **_: object) -> str:
        return "Please contact the hospital staff to book."


def _state(intent: str) -> dict:
    return {
        "final_response": "I found 2 doctors: Dr. Ananya Rao, Dr. Vikram Mehta. Which one?",
        "current_intent": intent,
        "extracted_entities": {},
        "user_input": "Which cardiologists do you have?",
        "conversation_language": "en",
        "tool_results": [],
    }


def test_tool_grounded_replies_are_not_rewritten() -> None:
    config = {"configurable": {"llm_provider": _RewritingProvider()}}
    out = respond_node(_state(AgentIntent.FIND_DOCTOR.value), config)
    assert out["final_response"].startswith("I found 2 doctors")


def test_general_replies_still_use_rewrite() -> None:
    config = {"configurable": {"llm_provider": _RewritingProvider()}}
    out = respond_node(_state(AgentIntent.GENERAL_GUIDANCE.value), config)
    assert out["final_response"] == "Please contact the hospital staff to book."
