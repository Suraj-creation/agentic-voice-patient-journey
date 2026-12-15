from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.modules.appointments.models import AppointmentStatus
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User
from app.modules.care.service import CLOSED_STATUSES, CareService
from app.modules.followups.models import FollowUpStatus
from app.modules.followups.service import FollowUpService
from app.modules.journeys.service import JourneyService
from app.modules.patients.service import PatientService
from app.modules.queue.service import QueueService
from app.modules.registrations.service import RegistrationService
from app.modules.visits.service import VisitService


class ContextManager:
    """Assembles sanitized, permission-checked journey context via domain services."""

    @staticmethod
    def build_patient_context(
        db: Session, *, actor: User, journey_id: UUID | None = None
    ) -> dict[str, Any]:
        patient = PatientService.get_for_user(db, user_id=actor.id)

        journey = None
        if journey_id is not None:
            journey = JourneyService.get_for_actor(db, journey_id=journey_id, actor=actor)
        else:
            try:
                journey = JourneyService.get_current_journey(db, actor=actor)
            except NotFoundError:
                journey = None

        appointments = AppointmentService.list_for_actor(db, actor=actor)
        upcoming_appts = [
            {
                "appointment_id": str(a.id),
                "scheduled_at": a.scheduled_at.isoformat(),
                "status": a.status.value,
            }
            for a in appointments
            if a.status in {AppointmentStatus.CONFIRMED, AppointmentStatus.PENDING}
        ]

        registrations = RegistrationService.list_for_actor(db, actor=actor)
        latest_reg = (
            registrations[0].verification_status.value if registrations else "not_submitted"
        )

        active_queue = None
        visits = VisitService.list_for_actor(db, actor=actor)
        if visits:
            try:
                q_pos = QueueService.get_position_for_visit(db, visit_id=visits[0].id, actor=actor)
                active_queue = {
                    "ticket_code": q_pos.queue_entry.ticket_code,
                    "status": q_pos.queue_entry.status.value,
                    "position_ahead": q_pos.position_ahead,
                    "estimated_wait_minutes": q_pos.estimated_wait_minutes,
                    "wait_time_is_synthetic_estimate": q_pos.wait_time_is_synthetic_estimate,
                    "wait_time_disclaimer": q_pos.wait_time_disclaimer,
                }
            except NotFoundError:
                active_queue = None

        follow_ups = FollowUpService.list_for_actor(db, actor=actor)
        scheduled_follow_ups = [
            {"scheduled_date": f.scheduled_date.isoformat(), "notes": f.notes}
            for f in follow_ups
            if f.status == FollowUpStatus.SCHEDULED
        ]

        next_appointment = None
        if upcoming_appts:
            first = min(upcoming_appts, key=lambda a: a["scheduled_at"])
            next_appointment = first["scheduled_at"]
        tasks = CareService.list_for_patient(db, actor=actor)
        unread = CareService.unread_for_patient(db, actor=actor)

        return {
            "patient_name": f"{patient.first_name} {patient.last_name}".strip(),
            "next_appointment": next_appointment,
            "open_care_tasks": sum(1 for t in tasks if t.status not in CLOSED_STATUSES),
            "unread_care_messages": len(unread),
            "patient_id": str(patient.id),
            "patient_code": patient.patient_code,
            "preferred_language": patient.preferred_language,
            "journey_id": str(journey.id) if journey else None,
            "current_stage": journey.current_stage.value if journey else None,
            "journey_status": journey.status.value if journey else None,
            "interruption_reason": journey.interruption_reason if journey else None,
            "upcoming_appointments": upcoming_appts,
            "registration_status": latest_reg,
            "active_queue": active_queue,
            "scheduled_follow_ups": scheduled_follow_ups,
        }
