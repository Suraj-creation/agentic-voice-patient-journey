"""Central SQLAlchemy model registry for Alembic metadata discovery."""

from app.agent.models import AgentCheckpoint, AgentExecutionState
from app.modules.admin.models import AuditEvent
from app.modules.ai_assistant.models import AIActionProposal, AIConversation, AIMessage
from app.modules.ai_assistant.voice.consent import VoiceConsentEvent
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User
from app.modules.billing.models import Invoice, Payment
from app.modules.care.models import CareTask, CareTaskMessage
from app.modules.departments.models import Department
from app.modules.discharge.models import Discharge
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.followups.models import FollowUp
from app.modules.journeys.models import JourneyEvent, PatientJourney
from app.modules.lab.models import LabOrder, LabResult
from app.modules.navigation.models import HospitalRoom
from app.modules.notifications.models import Notification
from app.modules.observability.models import AgentTurnTrace
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription
from app.modules.queue.models import QueueEntry
from app.modules.rag.models import KnowledgeChunk, KnowledgeDocument
from app.modules.registrations.models import Registration
from app.modules.visits.models import Visit

__all__ = [
    "User",
    "Patient",
    "Department",
    "Doctor",
    "DoctorAvailability",
    "HospitalRoom",
    "PatientJourney",
    "JourneyEvent",
    "Appointment",
    "Registration",
    "Visit",
    "QueueEntry",
    "Discharge",
    "FollowUp",
    "Notification",
    "AIConversation",
    "AIMessage",
    "AIActionProposal",
    "VoiceConsentEvent",
    "KnowledgeDocument",
    "KnowledgeChunk",
    "AgentCheckpoint",
    "AgentExecutionState",
    "CareTask",
    "CareTaskMessage",
    "LabOrder",
    "LabResult",
    "Prescription",
    "Invoice",
    "Payment",
    "AuditEvent",
    "AgentTurnTrace",
]
