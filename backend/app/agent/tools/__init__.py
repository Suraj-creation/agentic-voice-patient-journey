from functools import lru_cache

from app.agent.tool_registry import AgentToolRegistry
from app.agent.tools.appointment_tools import build_appointment_tools
from app.agent.tools.care_tools import build_care_tools
from app.agent.tools.discharge_tools import build_discharge_tools
from app.agent.tools.doctor_tools import build_doctor_tools
from app.agent.tools.followup_tools import build_followup_tools
from app.agent.tools.journey_tools import build_journey_tools
from app.agent.tools.knowledge_tools import build_knowledge_tools
from app.agent.tools.notification_tools import build_notification_tools
from app.agent.tools.patient_tools import build_patient_tools
from app.agent.tools.queue_tools import build_queue_tools
from app.agent.tools.registration_tools import build_registration_tools


def build_default_tool_registry() -> AgentToolRegistry:
    """Create and populate the complete validated backend tool registry."""
    registry = AgentToolRegistry()
    for builder in (
        build_doctor_tools,
        build_appointment_tools,
        build_patient_tools,
        build_journey_tools,
        build_registration_tools,
        build_queue_tools,
        build_discharge_tools,
        build_followup_tools,
        build_notification_tools,
        build_knowledge_tools,
        build_care_tools,
    ):
        registry.register_many(builder())
    return registry


@lru_cache(maxsize=1)
def get_default_tool_registry() -> AgentToolRegistry:
    """Return a cached singleton instance of the default AgentToolRegistry."""
    return build_default_tool_registry()
