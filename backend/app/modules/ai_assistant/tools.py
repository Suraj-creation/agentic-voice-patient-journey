from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.modules.appointments.schemas import AppointmentCreate
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User
from app.modules.departments.service import DepartmentService
from app.modules.discharge.service import DischargeService
from app.modules.doctors.service import DoctorService
from app.modules.followups.service import FollowUpService
from app.modules.journeys.service import JourneyService
from app.modules.notifications.service import NotificationService
from app.modules.queue.service import QueueService
from app.modules.rag.embeddings.base import EmbeddingProvider
from app.modules.rag.ingestion import KnowledgeIngestionService
from app.modules.rag.retriever import RAGRetriever
from app.modules.registrations.service import RegistrationService
from app.modules.visits.service import VisitService


class SearchDoctorsArgs(BaseModel):
    specialisation_or_department: str | None = Field(default=None, max_length=120)
    doctor_name: str | None = Field(default=None, max_length=120)


class AvailabilityArgs(BaseModel):
    target_date: date
    doctor_id: UUID | None = None
    department_id: UUID | None = None


class BookAppointmentArgs(BaseModel):
    doctor_id: UUID
    journey_id: UUID | None = None
    scheduled_at: datetime
    duration_minutes: int = Field(default=30, gt=0, le=240)
    reason_for_visit: str | None = Field(default=None, max_length=500)


class AssistantToolkit:
    """Controlled backend tool dispatcher; enforces RBAC and Pydantic validation."""

    @staticmethod
    def search_doctors(db: Session, *, args: SearchDoctorsArgs) -> list[dict[str, Any]]:
        departments = DepartmentService.list_departments(db, active_only=True)
        dept_map = {d.id: d for d in departments}

        matched_dept_id: UUID | None = None
        query = (args.specialisation_or_department or "").strip().lower()
        if query:
            for d in departments:
                if query in d.name.lower() or query == d.code.lower():
                    matched_dept_id = d.id
                    break

        doctors = DoctorService.list_doctors(
            db,
            department_id=matched_dept_id,
            specialisation=None if matched_dept_id else args.specialisation_or_department,
        )
        if args.doctor_name:
            name_q = args.doctor_name.lower()
            doctors = [doc for doc in doctors if name_q in doc.full_name.lower()]

        return [
            {
                "doctor_id": str(doc.id),
                "doctor_code": doc.doctor_code,
                "full_name": doc.full_name,
                "specialisation": doc.specialisation,
                "department_id": str(doc.department_id),
                "department_name": dept_map[doc.department_id].name
                if doc.department_id in dept_map
                else None,
            }
            for doc in doctors
        ]

    @staticmethod
    def get_appointment_availability(
        db: Session, *, args: AvailabilityArgs
    ) -> list[dict[str, Any]]:
        slots = AppointmentService.get_available_slots(
            db,
            target_date=args.target_date,
            doctor_id=args.doctor_id,
            department_id=args.department_id,
        )
        return [
            {
                "doctor_id": str(s.doctor_id),
                "doctor_name": s.doctor_name,
                "department_id": str(s.department_id),
                "scheduled_at": s.scheduled_at.isoformat(),
                "duration_minutes": s.duration_minutes,
            }
            for s in slots
        ]

    @staticmethod
    def book_appointment(
        db: Session, *, actor: User, args: BookAppointmentArgs
    ) -> dict[str, Any]:
        """Execute validated appointment booking strictly on authenticated caller's behalf."""
        appt = AppointmentService.book_appointment(
            db,
            actor=actor,
            payload=AppointmentCreate(
                doctor_id=args.doctor_id,
                journey_id=args.journey_id,
                scheduled_at=args.scheduled_at,
                duration_minutes=args.duration_minutes,
                reason_for_visit=args.reason_for_visit,
            ),
        )
        return {
            "appointment_id": str(appt.id),
            "doctor_id": str(appt.doctor_id),
            "journey_id": str(appt.journey_id) if appt.journey_id else None,
            "scheduled_at": appt.scheduled_at.isoformat(),
            "status": appt.status.value,
        }

    @staticmethod
    def get_journey_status(
        db: Session, *, actor: User, journey_id: UUID | None = None
    ) -> dict[str, Any]:
        try:
            journey = (
                JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
                if journey_id
                else JourneyService.get_current_journey(db, actor=actor)
            )
        except NotFoundError:
            return {"found": False, "current_stage": None, "status": None}

        return {
            "found": True,
            "journey_id": str(journey.id),
            "current_stage": journey.current_stage.value,
            "status": journey.status.value,
            "interruption_reason": journey.interruption_reason,
        }

    @staticmethod
    def get_registration_status(db: Session, *, actor: User) -> dict[str, Any]:
        regs = RegistrationService.list_for_actor(db, actor=actor)
        if not regs:
            return {"found": False, "verification_status": "not_submitted"}
        latest = regs[0]
        return {
            "found": True,
            "registration_id": str(latest.id),
            "verification_status": latest.verification_status.value,
            "rejection_reason": latest.rejection_reason,
            "submitted_at": latest.created_at.isoformat(),
        }

    @staticmethod
    def get_queue_status(db: Session, *, actor: User) -> dict[str, Any]:
        visits = VisitService.list_for_actor(db, actor=actor)
        if not visits:
            return {"found": False, "detail": "No hospital visits found."}
        latest_visit = visits[0]
        try:
            pos = QueueService.get_position_for_visit(
                db, visit_id=latest_visit.id, actor=actor
            )
            return {
                "found": True,
                "visit_id": str(latest_visit.id),
                "visit_status": latest_visit.status.value,
                "ticket_code": pos.queue_entry.ticket_code,
                "queue_status": pos.queue_entry.status.value,
                "position_ahead": pos.position_ahead,
                "estimated_wait_minutes": pos.estimated_wait_minutes,
                "wait_time_is_synthetic_estimate": pos.wait_time_is_synthetic_estimate,
                "wait_time_disclaimer": pos.wait_time_disclaimer,
            }
        except NotFoundError:
            return {
                "found": False,
                "visit_id": str(latest_visit.id),
                "visit_status": latest_visit.status.value,
                "detail": "Checked in, waiting for queue ticket assignment.",
            }

    @staticmethod
    def retrieve_hospital_knowledge(
        db: Session,
        *,
        english_query: str,
        embedding_provider: EmbeddingProvider | None = None,
        top_k: int | None = None,
        min_similarity: float | None = None,
    ) -> dict[str, Any]:
        KnowledgeIngestionService.ensure_seeded(db, embedding_provider=embedding_provider)
        citations, top_sim, sufficient = RAGRetriever.retrieve(
            db,
            query=english_query,
            embedding_provider=embedding_provider,
            top_k=top_k,
            min_similarity=min_similarity,
        )
        return {
            "sufficient_evidence": sufficient,
            "top_similarity": top_sim,
            "citations": [c.model_dump(mode="json") for c in citations],
        }

    @staticmethod
    def get_discharge_instructions(
        db: Session, *, actor: User, requested_language: str = "en"
    ) -> dict[str, Any]:
        visits = VisitService.list_for_actor(db, actor=actor)
        if not visits:
            return {"found": False, "detail": "No hospital visits found."}
        try:
            localized = DischargeService.get_localized_by_visit_for_actor(
                db,
                visit_id=visits[0].id,
                actor=actor,
                requested_language=requested_language,
            )
            return {"found": True, **localized.model_dump(mode="json")}
        except NotFoundError:
            return {"found": False, "detail": "No discharge record found for your latest visit."}

    @staticmethod
    def get_follow_up_info(db: Session, *, actor: User) -> dict[str, Any]:
        follow_ups = FollowUpService.list_for_actor(db, actor=actor)
        notifications = NotificationService.list_for_actor(db, actor=actor)
        return {
            "follow_ups": [
                {
                    "follow_up_id": str(f.id),
                    "scheduled_date": f.scheduled_date.isoformat(),
                    "status": f.status.value,
                    "notes": f.notes,
                }
                for f in follow_ups
            ],
            "notifications": [
                {
                    "notification_id": str(n.id),
                    "type": n.notification_type.value,
                    "message": n.message,
                    "scheduled_at": n.scheduled_at.isoformat(),
                    "delivery_status": n.delivery_status.value,
                }
                for n in notifications
            ],
        }
