import secrets
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, NotFoundError, ValidationDomainError
from app.core.hospital_time import as_utc
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.care.models import (
    CareQueue,
    CareTask,
    CareTaskKind,
    CareTaskMessage,
    CareTaskPriority,
    CareTaskStatus,
    ConsultMode,
    MessageVisibility,
)
from app.modules.care.schemas import (
    CareMessageCreate,
    CareMessagePatientRead,
    CareMessageStaffRead,
    CareTaskCreate,
    CareTaskPatientRead,
    CareTaskStaffRead,
    CareTaskUpdate,
    UnreadMessage,
)
from app.modules.doctors.models import Doctor
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.models import Patient
from app.modules.patients.service import PatientService

try:  # audit helper is owned by the admin module; stay importable without it
    from app.modules.admin.audit import record_audit
except ImportError:  # pragma: no cover
    record_audit = None  # type: ignore[assignment]

ESCALATE_AFTER = timedelta(hours=4)
CLOSED_STATUSES = frozenset(
    {CareTaskStatus.RESOLVED, CareTaskStatus.DECLINED, CareTaskStatus.CANCELLED}
)
DEFAULT_CONSULT_MODES = ["in_person", "video", "phone"]

# Role -> the one queue it serves (admin serves all; doctors are scoped to assigned tasks).
ROLE_QUEUE: dict[UserRole, CareQueue] = {
    UserRole.DOCTOR: CareQueue.DOCTOR,
    UserRole.NURSE: CareQueue.NURSING,
    UserRole.PHARMACIST: CareQueue.PHARMACY,
    UserRole.LAB_TECHNICIAN: CareQueue.LAB,
    UserRole.BILLING: CareQueue.BILLING,
    UserRole.RECEPTIONIST: CareQueue.FRONT_DESK,
}
_FORCED_QUEUE: dict[CareTaskKind, CareQueue] = {
    CareTaskKind.CONSULT: CareQueue.DOCTOR,
    CareTaskKind.REFILL: CareQueue.PHARMACY,
    CareTaskKind.REPORT_REQUEST: CareQueue.LAB,
    CareTaskKind.BILLING_QUERY: CareQueue.BILLING,
}


def _audit(db: Session, actor: User | None, action: str, task: CareTask, summary: str) -> None:
    if record_audit is not None:
        record_audit(db, actor, action, "care_task", task.id, summary)


def doctor_profile(db: Session, user: User) -> Doctor | None:
    return db.scalar(select(Doctor).where(Doctor.user_id == user.id))


def doctor_modes(doctor: Doctor) -> list[str]:
    """Modes the doctor offers. A missing or empty list means "not configured": allow all."""
    modes = getattr(doctor, "consultation_modes", None)
    return list(modes) if modes else list(DEFAULT_CONSULT_MODES)


def _notify(db: Session, task: CareTask, message: str) -> None:
    NotificationService.emit_for_patient(
        db,
        patient_id=task.patient_id,
        notification_type=NotificationType.GENERAL,
        message=message,
        deliver_immediately=True,
    )


# ---- views (the only place task data is shaped for callers) -----------------------------------


def _patient_message(m: CareTaskMessage) -> CareMessagePatientRead:
    return CareMessagePatientRead.model_validate(m)


def patient_view(task: CareTask) -> CareTaskPatientRead:
    """Patient/assistant view. Internal messages are filtered out here, by construction."""
    visible = [m for m in task.messages if m.visibility == MessageVisibility.PATIENT]
    unread = sum(1 for m in visible if m.author_role != "patient" and m.read_by_patient_at is None)
    return CareTaskPatientRead(
        id=task.id,
        queue=task.queue,
        kind=task.kind,
        subject=task.subject,
        status=task.status,
        priority=task.priority,
        assigned_doctor_id=task.assigned_doctor_id,
        assigned_doctor_name=task.assigned_doctor.full_name if task.assigned_doctor else None,
        consult_mode=task.consult_mode,
        preferred_time=task.preferred_time,
        scheduled_at=task.scheduled_at,
        meeting_url=task.meeting_url,
        created_at=task.created_at,
        updated_at=task.updated_at,
        messages=[_patient_message(m) for m in visible],
        unread_count=unread,
    )


def staff_view(task: CareTask) -> CareTaskStaffRead:
    patient = task.patient
    return CareTaskStaffRead(
        id=task.id,
        patient_id=task.patient_id,
        patient_name=f"{patient.first_name} {patient.last_name}".strip(),
        patient_code=patient.patient_code,
        queue=task.queue,
        kind=task.kind,
        subject=task.subject,
        status=task.status,
        priority=task.priority,
        assigned_doctor_id=task.assigned_doctor_id,
        assigned_doctor_name=task.assigned_doctor.full_name if task.assigned_doctor else None,
        assigned_user_id=task.assigned_user_id,
        consult_mode=task.consult_mode,
        preferred_time=task.preferred_time,
        scheduled_at=task.scheduled_at,
        meeting_url=task.meeting_url,
        escalate_after=task.escalate_after,
        related_id=task.related_id,
        created_at=task.created_at,
        updated_at=task.updated_at,
        messages=[CareMessageStaffRead.model_validate(m) for m in task.messages],
    )


# ---- access -----------------------------------------------------------------------------------


def _own_patient(db: Session, actor: User) -> Patient:
    return PatientService.get_for_user(db, user_id=actor.id)


def staff_can_access(db: Session, actor: User, task: CareTask) -> bool:
    role = actor.role
    if role == UserRole.ADMIN:
        return True
    if role == UserRole.DOCTOR:
        profile = doctor_profile(db, actor)
        return (
            profile is not None
            and task.queue == CareQueue.DOCTOR
            and task.assigned_doctor_id == profile.id
        )
    if role == UserRole.RECEPTIONIST:
        # Front desk also sees anything escalated so it can be re-routed.
        return task.queue == CareQueue.FRONT_DESK or task.status == CareTaskStatus.ESCALATED
    queue = ROLE_QUEUE.get(role)
    return queue is not None and task.queue == queue


def _load(db: Session, task_id: UUID) -> CareTask:
    task = db.get(CareTask, task_id)
    if task is None:
        raise NotFoundError("Care task not found.")
    return task


def _task_for_staff(db: Session, actor: User, task_id: UUID) -> CareTask:
    if actor.role == UserRole.PATIENT:
        raise ForbiddenError("Insufficient permissions.")
    task = _load(db, task_id)
    if not staff_can_access(db, actor, task):
        raise ForbiddenError("You do not have access to this task.")
    return task


def _task_for_patient(db: Session, actor: User, task_id: UUID) -> CareTask:
    patient = _own_patient(db, actor)
    task = db.get(CareTask, task_id)
    if task is None or task.patient_id != patient.id:
        raise NotFoundError("Care task not found.")  # never confirm another patient's task
    return task


# ---- service ----------------------------------------------------------------------------------


def new_meeting_url() -> str:
    """Unguessable video room for one consult. Staff can still replace it."""
    base = get_settings().VIDEO_MEETING_BASE_URL.rstrip("/")
    return f"{base}/purposive-{secrets.token_urlsafe(12)}"


class CareService:
    """Care task coordination between patients (and the assistant) and staff queues."""

    @staticmethod
    def _validate_doctor(db: Session, doctor_id: UUID | None) -> Doctor:
        if doctor_id is None:
            raise ValidationDomainError("A doctor must be chosen for this request.")
        doctor = db.get(Doctor, doctor_id)
        if doctor is None:
            raise NotFoundError("Doctor not found.")
        if not doctor.is_active:
            raise ValidationDomainError("This doctor is not currently available.")
        return doctor

    @staticmethod
    def _check_related(db: Session, patient_id: UUID, kind: CareTaskKind, related_id: UUID) -> None:
        # Imported here: these modules sit on top of care (they call CareService).
        from app.modules.billing.models import Invoice
        from app.modules.lab.models import LabOrder
        from app.modules.pharmacy.models import Prescription

        model: Any = {
            CareTaskKind.REFILL: Prescription,
            CareTaskKind.REPORT_REQUEST: LabOrder,
            CareTaskKind.BILLING_QUERY: Invoice,
        }.get(kind)
        if model is None:
            return
        record = db.get(model, related_id)
        if record is None or record.patient_id != patient_id:
            raise NotFoundError("Referenced record not found.")

    @staticmethod
    def _new_task(
        db: Session,
        *,
        patient_id: UUID,
        queue: CareQueue,
        kind: CareTaskKind,
        subject: str,
        status: CareTaskStatus,
        created_by: User | None,
        assigned_doctor_id: UUID | None = None,
        consult_mode: ConsultMode | None = None,
        preferred_time: datetime | None = None,
        priority: CareTaskPriority = CareTaskPriority.ROUTINE,
        related_id: UUID | None = None,
    ) -> CareTask:
        task = CareTask(
            patient_id=patient_id,
            queue=queue,
            kind=kind,
            subject=subject.strip(),
            status=status,
            priority=priority,
            assigned_doctor_id=assigned_doctor_id,
            consult_mode=consult_mode,
            meeting_url=new_meeting_url() if consult_mode == ConsultMode.VIDEO else None,
            preferred_time=preferred_time,
            related_id=related_id,
            escalate_after=utc_now() + ESCALATE_AFTER,
            created_by_user_id=created_by.id if created_by else None,
        )
        db.add(task)
        db.flush()
        return task

    @staticmethod
    def _add_message(
        db: Session,
        task: CareTask,
        *,
        body: str,
        visibility: MessageVisibility,
        user: User | None,
        role: str,
        name: str | None,
    ) -> CareTaskMessage:
        message = CareTaskMessage(
            task_id=task.id,
            author_user_id=user.id if user else None,
            author_role=role,
            author_name=name,
            visibility=visibility,
            body=body.strip(),
        )
        db.add(message)
        task.messages.append(message)
        task.updated_at = utc_now()
        return message

    @staticmethod
    def send_outbound(
        db: Session,
        *,
        patient_id: UUID,
        queue: CareQueue,
        subject: str,
        body: str,
        author: User | None,
        author_role: str,
        author_name: str | None,
        assigned_doctor_id: UUID | None = None,
        commit: bool = True,
    ) -> CareTask:
        """Start a staff-to-patient thread and notify the patient. Used by staff and seeds."""
        task = CareService._new_task(
            db,
            patient_id=patient_id,
            queue=queue,
            kind=CareTaskKind.OUTBOUND,
            subject=subject,
            status=CareTaskStatus.WAITING_PATIENT,
            created_by=author,
            assigned_doctor_id=assigned_doctor_id,
        )
        CareService._add_message(
            db,
            task,
            body=body,
            visibility=MessageVisibility.PATIENT,
            user=author,
            role=author_role,
            name=author_name,
        )
        _notify(db, task, f"New message from {author_name or 'your care team'}: {task.subject}")
        if commit:
            db.commit()
            db.refresh(task)
        return task

    @staticmethod
    def create_task(
        db: Session, *, actor: User, payload: CareTaskCreate | None = None, **fields: Any
    ) -> CareTaskPatientRead | CareTaskStaffRead:
        """Patients create tasks in their own name; staff may only start `outbound` tasks.

        Pass a CareTaskCreate, or its fields as keywords (queue=, kind=, subject=, message=, ...).
        """
        payload = payload or CareTaskCreate(**fields)
        if actor.role == UserRole.PATIENT:
            task = CareService._create_patient_task(db, actor, payload)
            return patient_view(task)
        task = CareService._create_staff_outbound(db, actor, payload)
        return staff_view(task)

    @staticmethod
    def _create_patient_task(db: Session, actor: User, payload: CareTaskCreate) -> CareTask:
        patient = _own_patient(db, actor)  # payload.patient_id is never trusted
        kind = payload.kind
        if kind == CareTaskKind.OUTBOUND:
            raise ForbiddenError("Only staff can start an outbound task.")
        queue = payload.queue
        forced = _FORCED_QUEUE.get(kind)
        if forced is not None:
            if queue not in (None, forced):
                raise ValidationDomainError(
                    f"A {kind.value} request goes to the {forced.value} queue."
                )
            queue = forced
        elif queue is None:
            queue = CareQueue.DOCTOR if payload.assigned_doctor_id else CareQueue.FRONT_DESK

        doctor_id: UUID | None = None
        consult_mode = None
        if queue == CareQueue.DOCTOR:
            doctor = CareService._validate_doctor(db, payload.assigned_doctor_id)
            doctor_id = doctor.id
            if kind == CareTaskKind.CONSULT:
                if payload.consult_mode is None:
                    raise ValidationDomainError("Choose video, phone or in person.")
                if payload.consult_mode.value not in doctor_modes(doctor):
                    raise ValidationDomainError(
                        f"{doctor.full_name} does not offer {payload.consult_mode.value} consults."
                    )
                consult_mode = payload.consult_mode
        elif payload.assigned_doctor_id is not None:
            raise ValidationDomainError("A doctor can only be chosen for the doctor queue.")

        if payload.related_id is not None:
            CareService._check_related(db, patient.id, kind, payload.related_id)

        priority = payload.priority
        if priority == CareTaskPriority.URGENT:
            priority = CareTaskPriority.SOON  # urgent needs the emergency route, not an inbox
        task = CareService._new_task(
            db,
            patient_id=patient.id,
            queue=queue,
            kind=kind,
            subject=payload.subject,
            status=CareTaskStatus.OPEN,
            created_by=actor,
            assigned_doctor_id=doctor_id,
            consult_mode=consult_mode,
            preferred_time=payload.preferred_time,
            priority=priority,
            related_id=payload.related_id,
        )
        CareService._add_message(
            db,
            task,
            body=payload.message,
            visibility=MessageVisibility.PATIENT,
            user=actor,
            role="patient",
            name=actor.full_name,
        )
        if kind == CareTaskKind.CONSULT:
            _audit(
                db, actor, "consult.requested", task, f"Consult requested ({consult_mode.value})"
            )
        db.commit()
        db.refresh(task)
        return task

    @staticmethod
    def _create_staff_outbound(db: Session, actor: User, payload: CareTaskCreate) -> CareTask:
        if actor.role not in ROLE_QUEUE and actor.role != UserRole.ADMIN:
            raise ForbiddenError("Insufficient permissions.")
        if payload.kind != CareTaskKind.OUTBOUND:
            raise ForbiddenError("Staff can only start outbound tasks.")
        if payload.patient_id is None or db.get(Patient, payload.patient_id) is None:
            raise NotFoundError("Patient profile not found.")

        doctor_id: UUID | None = None
        if actor.role == UserRole.ADMIN:
            if payload.queue is None:
                raise ValidationDomainError("queue is required for admin outbound tasks.")
            queue = payload.queue
            doctor_id = payload.assigned_doctor_id
        else:
            queue = ROLE_QUEUE[actor.role]
            if payload.queue not in (None, queue):
                raise ForbiddenError("You can only send from your own queue.")
        if actor.role == UserRole.DOCTOR:
            profile = doctor_profile(db, actor)
            if profile is None:
                raise ForbiddenError("Your account is not linked to a doctor profile.")
            doctor_id = profile.id
        if queue == CareQueue.DOCTOR and doctor_id is None:
            raise ValidationDomainError("assigned_doctor_id is required for the doctor queue.")

        return CareService.send_outbound(
            db,
            patient_id=payload.patient_id,
            queue=queue,
            subject=payload.subject,
            body=payload.message,
            author=actor,
            author_role=actor.role.value,
            author_name=actor.full_name,
            assigned_doctor_id=doctor_id,
        )

    # -- patient-facing reads (agent-callable) --

    @staticmethod
    def list_for_patient(
        db: Session,
        *,
        actor: User,
        patient_id: UUID | None = None,
        status: CareTaskStatus | None = None,
    ) -> list[CareTaskPatientRead]:
        """Patient-visible views only. Patients see their own; staff only what their role may."""
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
        elif patient_id is None:
            raise NotFoundError("patient_id is required for staff operations.")
        else:
            patient = db.get(Patient, patient_id)
            if patient is None:
                raise NotFoundError("Patient profile not found.")
        stmt = select(CareTask).where(CareTask.patient_id == patient.id)
        if status is not None:
            stmt = stmt.where(CareTask.status == status)
        tasks = db.scalars(stmt.order_by(CareTask.updated_at.desc())).all()
        if actor.role != UserRole.PATIENT:
            tasks = [t for t in tasks if staff_can_access(db, actor, t)]
        return [patient_view(t) for t in tasks]

    @staticmethod
    def get_for_patient(db: Session, *, actor: User, task_id: UUID) -> CareTaskPatientRead:
        return patient_view(_task_for_patient(db, actor, task_id))

    @staticmethod
    def unread_for_patient(db: Session, *, actor: User) -> list[UnreadMessage]:
        """Unread patient-visible staff messages, oldest first."""
        patient = _own_patient(db, actor)
        rows = db.execute(
            select(CareTaskMessage, CareTask.subject)
            .join(CareTask, CareTask.id == CareTaskMessage.task_id)
            .where(
                CareTask.patient_id == patient.id,
                CareTaskMessage.visibility == MessageVisibility.PATIENT,
                CareTaskMessage.author_role != "patient",
                CareTaskMessage.read_by_patient_at.is_(None),
            )
            .order_by(CareTaskMessage.created_at.asc())
        ).all()
        return [
            UnreadMessage(
                task_id=m.task_id,
                task_subject=subject,
                message_id=m.id,
                author_role=m.author_role,
                author_name=m.author_name,
                body=m.body,
                created_at=m.created_at,
            )
            for m, subject in rows
        ]

    @staticmethod
    def mark_read(db: Session, *, actor: User, task_id: UUID) -> int:
        task = _task_for_patient(db, actor, task_id)
        now = utc_now()
        count = 0
        for m in task.messages:
            if (
                m.visibility == MessageVisibility.PATIENT
                and m.author_role != "patient"
                and m.read_by_patient_at is None
            ):
                m.read_by_patient_at = now
                count += 1
        db.commit()
        return count

    @staticmethod
    def add_patient_message(
        db: Session, *, actor: User, task_id: UUID, body: str
    ) -> CareTaskPatientRead:
        task = _task_for_patient(db, actor, task_id)
        if task.status in CLOSED_STATUSES:
            raise ValidationDomainError("This request is closed. Please start a new one.")
        CareService._add_message(
            db,
            task,
            body=body,
            visibility=MessageVisibility.PATIENT,
            user=actor,
            role="patient",
            name=actor.full_name,
        )
        if task.status == CareTaskStatus.WAITING_PATIENT:
            task.status = CareTaskStatus.OPEN
        task.escalate_after = utc_now() + ESCALATE_AFTER
        db.commit()
        db.refresh(task)
        return patient_view(task)

    @staticmethod
    def cancel(db: Session, *, actor: User, task_id: UUID) -> CareTaskPatientRead:
        task = _task_for_patient(db, actor, task_id)
        if task.status in CLOSED_STATUSES:
            raise ValidationDomainError("This request is already closed.")
        task.status = CareTaskStatus.CANCELLED
        if task.kind == CareTaskKind.CONSULT:
            _audit(db, actor, "consult.cancelled", task, "Consult cancelled by patient")
        db.commit()
        db.refresh(task)
        return patient_view(task)

    # -- staff --

    @staticmethod
    def get_for_staff(db: Session, *, actor: User, task_id: UUID) -> CareTaskStaffRead:
        return staff_view(_task_for_staff(db, actor, task_id))

    @staticmethod
    def list_inbox(
        db: Session,
        *,
        actor: User,
        queue: CareQueue | None = None,
        status: CareTaskStatus | None = None,
        limit: int = 200,
    ) -> list[CareTaskStaffRead]:
        if actor.role != UserRole.ADMIN and actor.role not in ROLE_QUEUE:
            raise ForbiddenError("Insufficient permissions.")
        stmt = select(CareTask)
        if queue is not None:
            stmt = stmt.where(CareTask.queue == queue)
        if status is not None:
            stmt = stmt.where(CareTask.status == status)
        tasks = db.scalars(stmt.order_by(CareTask.created_at.desc())).all()
        visible = [t for t in tasks if staff_can_access(db, actor, t)][:limit]
        return [staff_view(t) for t in visible]

    @staticmethod
    def reply(
        db: Session, *, actor: User, task_id: UUID, payload: CareMessageCreate
    ) -> CareTaskStaffRead:
        task = _task_for_staff(db, actor, task_id)
        CareService._add_message(
            db,
            task,
            body=payload.body,
            visibility=payload.visibility,
            user=actor,
            role=actor.role.value,
            name=actor.full_name,
        )
        if payload.visibility == MessageVisibility.PATIENT:
            if task.status in (
                CareTaskStatus.OPEN,
                CareTaskStatus.IN_PROGRESS,
                CareTaskStatus.ESCALATED,
            ):
                task.status = CareTaskStatus.WAITING_PATIENT
            _notify(
                db, task, f"New message from {actor.full_name or 'your care team'}: {task.subject}"
            )
        db.commit()
        db.refresh(task)
        return staff_view(task)

    @staticmethod
    def update(
        db: Session, *, actor: User, task_id: UUID, payload: CareTaskUpdate
    ) -> CareTaskStaffRead:
        task = _task_for_staff(db, actor, task_id)
        changes = payload.model_dump(exclude_unset=True)
        if "scheduled_at" in changes:
            task.scheduled_at = payload.scheduled_at
        if "assigned_user_id" in changes:
            if (
                payload.assigned_user_id is not None
                and db.get(User, payload.assigned_user_id) is None
            ):
                raise NotFoundError("Assignee not found.")
            task.assigned_user_id = payload.assigned_user_id
        if payload.priority is not None:
            task.priority = payload.priority
        if payload.meeting_url is not None:
            task.meeting_url = payload.meeting_url
        new_status = payload.status
        if new_status is not None and new_status != task.status:
            if new_status == CareTaskStatus.SCHEDULED and task.scheduled_at is None:
                raise ValidationDomainError("scheduled_at is required to schedule a task.")
            old = task.status
            task.status = new_status
            if new_status in (CareTaskStatus.OPEN, CareTaskStatus.IN_PROGRESS):
                task.escalate_after = utc_now() + ESCALATE_AFTER
            if task.kind == CareTaskKind.CONSULT:
                _audit(
                    db,
                    actor,
                    "consult.status",
                    task,
                    f"Consult status {old.value} -> {new_status.value}",
                )
            if task.kind != CareTaskKind.OUTBOUND and new_status in (
                CareTaskStatus.SCHEDULED,
                CareTaskStatus.DECLINED,
                CareTaskStatus.RESOLVED,
            ):
                _notify(
                    db,
                    task,
                    f"Your request '{task.subject}' is now {new_status.value.replace('_', ' ')}.",
                )
        task.updated_at = utc_now()
        db.commit()
        db.refresh(task)
        return staff_view(task)

    # -- scheduler --

    @staticmethod
    def escalate_overdue(db: Session, now: datetime | None = None) -> list[CareTask]:
        """Mark open/in-progress tasks past `escalate_after` as escalated.

        Escalated tasks appear in the front-desk and admin inboxes (see staff_can_access).
        """
        now = as_utc(now or utc_now())
        candidates = db.scalars(
            select(CareTask).where(
                CareTask.status.in_((CareTaskStatus.OPEN, CareTaskStatus.IN_PROGRESS)),
                CareTask.escalate_after <= now,
            )
            .with_for_update(skip_locked=True)
        ).all()
        escalated = [t for t in candidates if as_utc(t.escalate_after) <= now]
        for task in escalated:
            task.status = CareTaskStatus.ESCALATED
            CareService._add_message(
                db,
                task,
                body="Auto-escalated: no staff response within 4 hours.",
                visibility=MessageVisibility.INTERNAL,
                user=None,
                role="system",
                name="System",
            )
            _audit(db, None, "care_task.escalated", task, f"Escalated '{task.subject}'")
        if escalated:
            db.commit()
        return escalated


escalate_overdue = CareService.escalate_overdue
