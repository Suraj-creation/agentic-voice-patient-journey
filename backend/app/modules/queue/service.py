from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationDomainError
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.departments.models import Department
from app.modules.journeys.models import JourneyTriggerSource, PatientJourney
from app.modules.journeys.service import JourneyService
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.service import PatientService
from app.modules.queue.models import QueueEntry, QueueStatus
from app.modules.queue.schemas import (
    QueueBoardItemRead,
    QueueEntryCreate,
    QueueEntryRead,
    QueuePositionRead,
)
from app.modules.visits.models import Visit, VisitStatus
from app.modules.visits.service import VisitService

ESTIMATED_MINUTES_PER_PATIENT = 12
WAIT_TIME_DISCLAIMER = "Simulated queue wait estimate for demonstration only."

ALLOWED_QUEUE_TRANSITIONS: dict[QueueStatus, set[QueueStatus]] = {
    QueueStatus.WAITING: {
        QueueStatus.CALLED,
        QueueStatus.SERVING,
        QueueStatus.SKIPPED,
        QueueStatus.COMPLETED,
    },
    QueueStatus.CALLED: {
        QueueStatus.SERVING,
        QueueStatus.SKIPPED,
        QueueStatus.COMPLETED,
        QueueStatus.WAITING,
    },
    QueueStatus.SERVING: {QueueStatus.COMPLETED, QueueStatus.SKIPPED},
    QueueStatus.SKIPPED: {QueueStatus.WAITING, QueueStatus.CALLED},
    QueueStatus.COMPLETED: set(),
}


def compute_simulated_wait_minutes(
    *, status: QueueStatus, position_ahead: int, active_serving: bool = False
) -> int:
    """Deterministic prototype wait-time estimator; never delegated to an LLM."""
    if status in {QueueStatus.SERVING, QueueStatus.COMPLETED, QueueStatus.SKIPPED}:
        return 0
    if status == QueueStatus.CALLED:
        return 3
    if position_ahead == 0 and not active_serving:
        return 5
    return (position_ahead + (1 if active_serving else 0)) * ESTIMATED_MINUTES_PER_PATIENT


class QueueService:
    """Domain service for outpatient department queue ticketing and position lookup."""

    @staticmethod
    def create_queue_entry(
        db: Session, *, payload: QueueEntryCreate, actor: User | None = None
    ) -> QueueEntry:
        visit = db.get(Visit, payload.visit_id)
        if visit is None:
            raise NotFoundError("Visit not found.")
        if visit.status in {VisitStatus.DISCHARGED, VisitStatus.CANCELLED}:
            raise ValidationDomainError("Cannot enqueue a discharged or cancelled visit.")

        existing = db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
        if existing is not None:
            raise ConflictError("A queue entry already exists for this visit.")

        dept = db.get(Department, payload.department_id)
        if dept is None:
            raise NotFoundError("Department not found.")

        q_date = payload.queue_date or utc_now().date()
        max_num = (
            db.scalar(
                select(func.max(QueueEntry.queue_number)).where(
                    QueueEntry.department_id == dept.id,
                    QueueEntry.queue_date == q_date,
                )
            )
            or 0
        )
        next_num = max_num + 1
        ticket_code = f"{dept.code.upper()[:6]}-{next_num:03d}"

        entry = QueueEntry(
            visit_id=visit.id,
            department_id=dept.id,
            queue_date=q_date,
            queue_number=next_num,
            ticket_code=ticket_code,
            status=QueueStatus.WAITING,
        )
        visit.status = VisitStatus.WAITING
        db.add(entry)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Queue number conflict occurred; please retry.") from exc

        if visit.journey_id is not None:
            journey = db.get(PatientJourney, visit.journey_id)
            if journey is not None:
                JourneyService.record_audit_event(
                    db,
                    journey=journey,
                    event_type="queue_ticket_issued",
                    trigger_source=JourneyTriggerSource.STAFF_ACTION,
                    actor=actor,
                    notes=f"Queue ticket {entry.ticket_code} issued.",
                    metadata={"queue_id": str(entry.id), "ticket_code": entry.ticket_code},
                )

        NotificationService.emit_for_patient(
            db,
            patient_id=visit.patient_id,
            notification_type=NotificationType.QUEUE_UPDATE,
            message=(
                f"Queue ticket {entry.ticket_code} issued for {dept.name}. "
                "Monitor Visit & Queue Status for your simulated wait estimate."
            ),
            deliver_immediately=True,
        )

        db.commit()
        db.refresh(entry)
        return entry

    @staticmethod
    def update_status(
        db: Session, *, queue_id: UUID, new_status: QueueStatus, actor: User | None = None
    ) -> QueueEntry:
        entry = db.get(QueueEntry, queue_id)
        if entry is None:
            raise NotFoundError("Queue entry not found.")
        if new_status != entry.status:
            allowed = ALLOWED_QUEUE_TRANSITIONS.get(entry.status, set())
            if new_status not in allowed:
                raise ValidationDomainError(
                    f"Cannot move queue ticket from '{entry.status.value}' "
                    f"to '{new_status.value}'."
                )

        entry.status = new_status
        visit = db.get(Visit, entry.visit_id)
        if new_status == QueueStatus.CALLED:
            entry.called_at = utc_now()
        elif new_status == QueueStatus.SERVING and visit is not None:
            visit.status = VisitStatus.IN_CONSULTATION

        if visit is not None:
            if visit.journey_id is not None:
                journey = db.get(PatientJourney, visit.journey_id)
                if journey is not None:
                    JourneyService.record_audit_event(
                        db,
                        journey=journey,
                        event_type=f"queue_{new_status.value}",
                        trigger_source=JourneyTriggerSource.STAFF_ACTION,
                        actor=actor,
                        notes=(
                            f"Queue ticket {entry.ticket_code} updated to {new_status.value}."
                        ),
                        metadata={"queue_id": str(entry.id), "status": new_status.value},
                    )
            NotificationService.emit_for_patient(
                db,
                patient_id=visit.patient_id,
                notification_type=NotificationType.QUEUE_UPDATE,
                message=(
                    f"Queue ticket {entry.ticket_code} status is now "
                    f"{new_status.value.upper()}."
                ),
                deliver_immediately=True,
            )

        db.commit()
        db.refresh(entry)
        return entry

    @staticmethod
    def call_next_waiting(
        db: Session,
        *,
        department_id: UUID,
        actor: User,
        queue_date: date | None = None,
    ) -> QueueEntry:
        target_date = queue_date or utc_now().date()
        next_entry = db.scalar(
            select(QueueEntry)
            .where(
                QueueEntry.department_id == department_id,
                QueueEntry.queue_date == target_date,
                QueueEntry.status == QueueStatus.WAITING,
            )
            .order_by(QueueEntry.queue_number.asc())
        )
        if next_entry is None:
            raise NotFoundError("No waiting queue entries found in this department.")
        return QueueService.update_status(
            db, queue_id=next_entry.id, new_status=QueueStatus.CALLED, actor=actor
        )

    @staticmethod
    def get_position_for_visit(
        db: Session, *, visit_id: UUID, actor: User
    ) -> QueuePositionRead:
        visit = VisitService.get_for_actor(db, visit_id=visit_id, actor=actor)
        entry = db.scalar(select(QueueEntry).where(QueueEntry.visit_id == visit.id))
        if entry is None:
            raise NotFoundError("Queue entry not found for this visit.")

        if entry.status in {QueueStatus.WAITING, QueueStatus.CALLED}:
            ahead = (
                db.scalar(
                    select(func.count(QueueEntry.id)).where(
                        QueueEntry.department_id == entry.department_id,
                        QueueEntry.queue_date == entry.queue_date,
                        QueueEntry.queue_number < entry.queue_number,
                        QueueEntry.status.in_([QueueStatus.WAITING, QueueStatus.CALLED]),
                    )
                )
                or 0
            )
        else:
            ahead = 0

        serving_count = (
            db.scalar(
                select(func.count(QueueEntry.id)).where(
                    QueueEntry.department_id == entry.department_id,
                    QueueEntry.queue_date == entry.queue_date,
                    QueueEntry.status == QueueStatus.SERVING,
                )
            )
            or 0
        )
        est_wait = compute_simulated_wait_minutes(
            status=entry.status,
            position_ahead=ahead,
            active_serving=serving_count > 0,
        )

        return QueuePositionRead(
            queue_entry=QueueEntryRead.model_validate(entry),
            position_ahead=ahead,
            estimated_wait_minutes=est_wait,
            wait_time_is_synthetic_estimate=True,
            wait_time_disclaimer=WAIT_TIME_DISCLAIMER,
        )

    @staticmethod
    def list_department_queue(
        db: Session,
        *,
        department_id: UUID,
        actor: User,
        queue_date: date | None = None,
    ) -> list[QueueBoardItemRead]:
        target_date = queue_date or utc_now().date()
        caller_patient_id: UUID | None = None
        if actor.role == UserRole.PATIENT:
            caller_patient_id = PatientService.get_for_user(db, user_id=actor.id).id
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")

        rows = db.execute(
            select(QueueEntry, Visit)
            .join(Visit, QueueEntry.visit_id == Visit.id)
            .where(
                QueueEntry.department_id == department_id,
                QueueEntry.queue_date == target_date,
                QueueEntry.status.in_(
                    [QueueStatus.WAITING, QueueStatus.CALLED, QueueStatus.SERVING]
                ),
            )
            .order_by(QueueEntry.queue_number.asc())
        ).all()

        has_active_serving = any(entry.status == QueueStatus.SERVING for entry, _ in rows)
        waiting_ahead = 0
        board: list[QueueBoardItemRead] = []
        for entry, visit in rows:
            is_mine = caller_patient_id is not None and visit.patient_id == caller_patient_id
            pos_ahead = (
                waiting_ahead
                if entry.status in {QueueStatus.WAITING, QueueStatus.CALLED}
                else 0
            )
            est_wait = compute_simulated_wait_minutes(
                status=entry.status,
                position_ahead=pos_ahead,
                active_serving=has_active_serving,
            )
            board.append(
                QueueBoardItemRead(
                    queue_id=entry.id,
                    ticket_code=entry.ticket_code,
                    queue_number=entry.queue_number,
                    department_id=entry.department_id,
                    status=entry.status,
                    called_at=entry.called_at,
                    position_ahead=pos_ahead,
                    estimated_wait_minutes=est_wait,
                    wait_time_is_synthetic_estimate=True,
                    wait_time_disclaimer=WAIT_TIME_DISCLAIMER,
                    is_mine=is_mine,
                    visit_id=visit.id if actor.role in STAFF_ROLES or is_mine else None,
                )
            )
            if entry.status in {QueueStatus.WAITING, QueueStatus.CALLED}:
                waiting_ahead += 1
        return board
