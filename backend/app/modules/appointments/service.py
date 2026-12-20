from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationDomainError,
)
from app.core.hospital_time import (
    format_hospital,
    hospital_day_bounds_utc,
    hospital_local_to_utc,
    to_hospital,
)
from app.db.base import utc_now
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.appointments.schemas import (
    AppointmentCreate,
    AppointmentRescheduleRequest,
    AvailableSlotRead,
)
from app.modules.auth.models import User, UserRole
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.journeys.models import (
    JourneyStage,
    JourneyTriggerSource,
    PatientJourney,
)
from app.modules.journeys.service import JourneyService
from app.modules.journeys.state_machine import validate_stage_transition
from app.modules.notifications.models import NotificationType
from app.modules.notifications.service import NotificationService
from app.modules.patients.service import PatientService


def _utcnow() -> datetime:
    """Current instant; module-level so tests can pin it."""
    return datetime.now(timezone.utc)


def _ensure_not_past(scheduled_utc: datetime) -> None:
    if scheduled_utc <= _utcnow():
        raise ValidationDomainError("That time has already passed. Please choose a later slot.")


def _normalize_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AppointmentService:
    """Concurrency-safe domain service for slot discovery and appointment booking."""

    @staticmethod
    def get_available_slots(
        db: Session,
        *,
        target_date: date,
        doctor_id: UUID | None = None,
        department_id: UUID | None = None,
        through_date: date | None = None,
    ) -> list[AvailableSlotRead]:
        doc_stmt = select(Doctor).where(Doctor.is_active.is_(True))
        if doctor_id is not None:
            doc_stmt = doc_stmt.where(Doctor.id == doctor_id)
        if department_id is not None:
            doc_stmt = doc_stmt.where(Doctor.department_id == department_id)
        doctors = list(db.scalars(doc_stmt.order_by(Doctor.full_name.asc())).all())
        if not doctors:
            return []

        # target_date is a hospital-local calendar date; windows are hospital wall-clock times.
        last_date = through_date or target_date
        day_start, _ = hospital_day_bounds_utc(target_date)
        _, day_end = hospital_day_bounds_utc(last_date)
        doctor_ids = [d.id for d in doctors]

        booked_rows = db.execute(
            select(Appointment.doctor_id, Appointment.scheduled_at).where(
                Appointment.doctor_id.in_(doctor_ids),
                Appointment.scheduled_at >= day_start,
                Appointment.scheduled_at < day_end,
                Appointment.status != AppointmentStatus.CANCELLED,
            )
        ).all()
        booked_set = {(row[0], _normalize_utc(row[1])) for row in booked_rows}

        windows_by_day: dict[tuple[UUID, int], list[DoctorAvailability]] = {}
        windows = db.scalars(
            select(DoctorAvailability)
            .where(DoctorAvailability.doctor_id.in_(doctor_ids), DoctorAvailability.is_available)
            .order_by(DoctorAvailability.start_time.asc())
        )
        for window in windows:
            windows_by_day.setdefault((window.doctor_id, window.day_of_week), []).append(window)

        now = _utcnow()
        slots: list[AvailableSlotRead] = []
        for offset in range((last_date - target_date).days + 1):
            day = target_date + timedelta(days=offset)
            for doctor in doctors:
                for win in windows_by_day.get((doctor.id, day.weekday()), []):
                    cursor = datetime.combine(day, win.start_time)
                    end_dt = datetime.combine(day, win.end_time)
                    step = timedelta(minutes=win.slot_duration_minutes)
                    while cursor + step <= end_dt:
                        slot_utc = hospital_local_to_utc(day, cursor.time())
                        if slot_utc > now and (doctor.id, slot_utc) not in booked_set:
                            slots.append(
                                AvailableSlotRead(
                                    doctor_id=doctor.id,
                                    doctor_name=doctor.full_name,
                                    department_id=doctor.department_id,
                                    scheduled_at=slot_utc,
                                    duration_minutes=win.slot_duration_minutes,
                                )
                            )
                        cursor += step
        return sorted(slots, key=lambda slot: slot.scheduled_at) if through_date else slots

    @staticmethod
    def _validate_doctor_and_window(
        db: Session, *, doctor_id: UUID, scheduled_utc: datetime
    ) -> Doctor:
        doctor = db.get(Doctor, doctor_id)
        if doctor is None:
            raise NotFoundError("Doctor not found.")
        if not doctor.is_active:
            raise ValidationDomainError("Selected doctor is currently inactive.")
        _ensure_not_past(scheduled_utc)

        has_any_windows = (
            db.scalar(
                select(DoctorAvailability.id).where(DoctorAvailability.doctor_id == doctor.id)
            )
            is not None
        )
        if has_any_windows:
            local = to_hospital(scheduled_utc)
            weekday = local.weekday()
            slot_time = local.time()
            matching_window = db.scalar(
                select(DoctorAvailability).where(
                    DoctorAvailability.doctor_id == doctor.id,
                    DoctorAvailability.day_of_week == weekday,
                    DoctorAvailability.is_available.is_(True),
                    DoctorAvailability.start_time <= slot_time,
                    DoctorAvailability.end_time > slot_time,
                )
            )
            if matching_window is None:
                raise ValidationDomainError(
                    "Requested appointment time is outside the doctor's availability."
                )
        return doctor

    @staticmethod
    def _create_appointment_in_tx(
        db: Session,
        *,
        patient_id: UUID,
        doctor_id: UUID,
        journey: PatientJourney | None,
        scheduled_utc: datetime,
        duration_minutes: int,
        reason_for_visit: str | None,
        actor: User | None = None,
        event_type: str = "appointment_booked",
    ) -> Appointment:
        AppointmentService._validate_doctor_and_window(
            db, doctor_id=doctor_id, scheduled_utc=scheduled_utc
        )
        if journey is not None:
            validate_stage_transition(
                current_stage=journey.current_stage,
                current_status=journey.status,
                target_stage=JourneyStage.APPOINTMENT,
            )

        # Lock existing active slot if present (PostgreSQL row lock) and check conflict
        conflict_stmt = select(Appointment).where(
            Appointment.doctor_id == doctor_id,
            Appointment.scheduled_at == scheduled_utc,
            Appointment.status != AppointmentStatus.CANCELLED,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            conflict_stmt = conflict_stmt.with_for_update()

        existing = db.scalar(conflict_stmt)
        if existing is not None:
            raise ConflictError(
                "This doctor already has an active booking at the requested time slot."
            )

        appointment = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            journey_id=journey.id if journey else None,
            scheduled_at=scheduled_utc,
            duration_minutes=duration_minutes,
            status=AppointmentStatus.CONFIRMED,
            reason_for_visit=reason_for_visit,
        )
        db.add(appointment)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError(
                "Selected doctor and time slot were just booked by another request."
            ) from exc

        if journey is not None:
            trigger = (
                JourneyTriggerSource.PATIENT_ACTION
                if actor and actor.role == UserRole.PATIENT
                else JourneyTriggerSource.STAFF_ACTION
            )
            JourneyService.transition_stage(
                db,
                journey=journey,
                target_stage=JourneyStage.APPOINTMENT,
                trigger_source=trigger,
                actor=actor,
                event_type=event_type,
                notes=f"Appointment confirmed for {format_hospital(scheduled_utc)}.",
                metadata={"appointment_id": str(appointment.id)},
            )

        now = utc_now()
        NotificationService.emit_for_patient(
            db,
            patient_id=patient_id,
            notification_type=NotificationType.APPOINTMENT_CONFIRMATION,
            message=f"Appointment confirmed for {format_hospital(scheduled_utc)}.",
            scheduled_at=now,
            deliver_immediately=True,
        )
        reminder_at = max(now, scheduled_utc - timedelta(hours=24))
        NotificationService.emit_for_patient(
            db,
            patient_id=patient_id,
            notification_type=NotificationType.APPOINTMENT_REMINDER,
            message=(
                f"Reminder: Upcoming hospital appointment scheduled at "
                f"{format_hospital(scheduled_utc)}."
            ),
            scheduled_at=reminder_at,
            deliver_immediately=False,
        )
        return appointment

    @staticmethod
    def book_appointment(db: Session, *, actor: User, payload: AppointmentCreate) -> Appointment:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=payload.patient_id
        )
        journey: PatientJourney | None = None
        if payload.journey_id is not None:
            journey = JourneyService.get_for_actor(db, journey_id=payload.journey_id, actor=actor)
            if journey.patient_id != patient.id:
                raise ForbiddenError("Journey does not belong to the target patient.")

        scheduled_utc = _normalize_utc(payload.scheduled_at)
        appointment = AppointmentService._create_appointment_in_tx(
            db,
            patient_id=patient.id,
            doctor_id=payload.doctor_id,
            journey=journey,
            scheduled_utc=scheduled_utc,
            duration_minutes=payload.duration_minutes,
            reason_for_visit=payload.reason_for_visit,
            actor=actor,
        )
        db.commit()
        db.refresh(appointment)
        return appointment

    @staticmethod
    def list_for_actor(
        db: Session,
        *,
        actor: User,
        patient_id: UUID | None = None,
        doctor_id: UUID | None = None,
        status_filter: AppointmentStatus | None = None,
    ) -> list[Appointment]:
        stmt = select(Appointment)
        if actor.role == UserRole.PATIENT:
            patient = PatientService.resolve_patient_for_actor(
                db, actor=actor, requested_patient_id=patient_id
            )
            stmt = stmt.where(Appointment.patient_id == patient.id)
        elif actor.role in STAFF_ROLES:
            if patient_id is not None:
                stmt = stmt.where(Appointment.patient_id == patient_id)
        else:
            raise ForbiddenError("Insufficient permissions.")

        if doctor_id is not None:
            stmt = stmt.where(Appointment.doctor_id == doctor_id)
        if status_filter is not None:
            stmt = stmt.where(Appointment.status == status_filter)
        return list(db.scalars(stmt.order_by(Appointment.scheduled_at.asc())).all())

    @staticmethod
    def get_for_actor(db: Session, *, appointment_id: UUID, actor: User) -> Appointment:
        appointment = db.get(Appointment, appointment_id)
        if appointment is None:
            raise NotFoundError("Appointment not found.")
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if appointment.patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to access this appointment.")
        elif actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")
        return appointment

    @staticmethod
    def cancel_appointment(db: Session, *, appointment_id: UUID, actor: User) -> Appointment:
        appointment = AppointmentService.get_for_actor(
            db, appointment_id=appointment_id, actor=actor
        )
        if appointment.status not in {AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED}:
            raise ValidationDomainError(
                f"Cannot cancel appointment in '{appointment.status.value}' status."
            )
        appointment.status = AppointmentStatus.CANCELLED
        if appointment.journey_id is not None:
            journey = db.get(PatientJourney, appointment.journey_id)
            if journey is not None:
                trigger = (
                    JourneyTriggerSource.PATIENT_ACTION
                    if actor.role == UserRole.PATIENT
                    else JourneyTriggerSource.STAFF_ACTION
                )
                remaining_active = db.scalar(
                    select(Appointment.id).where(
                        Appointment.journey_id == journey.id,
                        Appointment.id != appointment.id,
                        Appointment.status != AppointmentStatus.CANCELLED,
                    )
                )
                if journey.current_stage == JourneyStage.APPOINTMENT and remaining_active is None:
                    JourneyService.transition_stage(
                        db,
                        journey=journey,
                        target_stage=JourneyStage.ENQUIRY,
                        trigger_source=trigger,
                        actor=actor,
                        event_type="appointment_cancelled",
                        notes="Appointment cancelled; journey returned to ENQUIRY.",
                        metadata={"appointment_id": str(appointment.id)},
                    )
                else:
                    JourneyService.record_audit_event(
                        db,
                        journey=journey,
                        event_type="appointment_cancelled",
                        trigger_source=trigger,
                        actor=actor,
                        notes="Appointment cancelled.",
                        metadata={"appointment_id": str(appointment.id)},
                    )
        db.commit()
        db.refresh(appointment)
        return appointment

    @staticmethod
    def reschedule_appointment(
        db: Session,
        *,
        appointment_id: UUID,
        actor: User,
        payload: AppointmentRescheduleRequest,
    ) -> Appointment:
        old_appt = AppointmentService.get_for_actor(db, appointment_id=appointment_id, actor=actor)
        if old_appt.status not in {AppointmentStatus.PENDING, AppointmentStatus.CONFIRMED}:
            raise ValidationDomainError(
                f"Cannot reschedule appointment in '{old_appt.status.value}' status."
            )

        target_doctor_id = payload.new_doctor_id or old_appt.doctor_id
        new_scheduled_utc = _normalize_utc(payload.new_scheduled_at)
        if target_doctor_id == old_appt.doctor_id and new_scheduled_utc == _normalize_utc(
            old_appt.scheduled_at
        ):
            raise ValidationDomainError("New appointment time must differ from current slot.")

        _ensure_not_past(new_scheduled_utc)  # before mutating old_appt
        journey = db.get(PatientJourney, old_appt.journey_id) if old_appt.journey_id else None

        # Atomic transaction: cancel old appointment and book new slot; roll back both on conflict
        old_appt.status = AppointmentStatus.CANCELLED
        db.flush()

        new_appt = AppointmentService._create_appointment_in_tx(
            db,
            patient_id=old_appt.patient_id,
            doctor_id=target_doctor_id,
            journey=journey,
            scheduled_utc=new_scheduled_utc,
            duration_minutes=old_appt.duration_minutes,
            reason_for_visit=payload.reason_for_visit or old_appt.reason_for_visit,
            actor=actor,
            event_type="appointment_rescheduled",
        )
        db.commit()
        db.refresh(new_appt)
        return new_appt
