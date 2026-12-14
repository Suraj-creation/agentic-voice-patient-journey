from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from alembic.config import Config
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.appointments.schemas import AppointmentRead
from app.modules.auth.models import User, UserRole
from app.modules.auth.schemas import UserRead
from app.modules.doctors.models import Department, Doctor, DoctorAvailability
from app.modules.doctors.schemas import (
    DepartmentRead,
    DoctorAvailabilityCreate,
    DoctorAvailabilityRead,
    DoctorRead,
)
from app.modules.followups.models import (
    DeliveryStatus,
    FollowUp,
    FollowUpStatus,
    Notification,
    NotificationType,
)
from app.modules.followups.schemas import FollowUpRead, NotificationRead
from app.modules.journeys.models import JourneyStage, JourneyStatus, PatientJourney
from app.modules.journeys.schemas import PatientJourneyRead
from app.modules.patients.models import Patient
from app.modules.patients.schemas import PatientRead
from app.modules.registrations.models import Registration, VerificationStatus
from app.modules.registrations.schemas import RegistrationRead
from app.modules.visits.models import (
    Discharge,
    DischargeApprovalStatus,
    QueueEntry,
    QueueStatus,
    Visit,
    VisitStatus,
)
from app.modules.visits.schemas import DischargeRead, QueueEntryRead, VisitRead

EXPECTED_TABLES = {
    "users",
    "patients",
    "departments",
    "doctors",
    "doctor_availabilities",
    "patient_journeys",
    "journey_events",
    "appointments",
    "registrations",
    "visits",
    "queue_entries",
    "discharges",
    "follow_ups",
    "notifications",
    "ai_conversations",
    "ai_messages",
    "ai_action_proposals",
    "knowledge_documents",
    "knowledge_chunks",
}


def test_alembic_upgrade_and_downgrade_creates_all_13_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "alembic_verify.db"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        alembic_cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        command.upgrade(alembic_cfg, "head")

        engine = create_engine(db_url)
        tables = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables)
        assert "alembic_version" in tables

        command.downgrade(alembic_cfg, "base")
        tables_after_downgrade = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.isdisjoint(tables_after_downgrade)
        engine.dispose()
    finally:
        get_settings.cache_clear()


def test_all_13_entities_relationships_double_booking_and_schemas(db_session: Session) -> None:
    staff = User(
        email="staff.verifier@example.com",
        password_hash="argon2id$hashed$not-plaintext",
        full_name="Sam Reception",
        role=UserRole.RECEPTIONIST,
    )
    patient_user = User(
        email="patient.one@example.com",
        password_hash="argon2id$hashed$not-plaintext",
        full_name="Alice Patient",
        role=UserRole.PATIENT,
    )
    doctor_user = User(
        email="dr.vance@example.com",
        password_hash="argon2id$hashed$not-plaintext",
        full_name="Dr. Elena Vance",
        role=UserRole.DOCTOR,
    )
    db_session.add_all([staff, patient_user, doctor_user])
    db_session.flush()

    dept = Department(
        code="CARDIO",
        name="Cardiology",
        description="Heart clinic",
        floor_location="Floor 2",
    )
    db_session.add(dept)
    db_session.flush()

    doctor = Doctor(
        doctor_code="DOC-001",
        user_id=doctor_user.id,
        department_id=dept.id,
        full_name="Dr. Elena Vance",
        specialisation="Cardiology",
        is_active=True,
    )
    db_session.add(doctor)
    db_session.flush()

    avail = DoctorAvailability(
        doctor_id=doctor.id,
        day_of_week=1,
        start_time=time(9, 0),
        end_time=time(13, 0),
        slot_duration_minutes=30,
        is_available=True,
    )
    db_session.add(avail)

    patient_a = Patient(
        patient_code="PAT-001",
        user_id=patient_user.id,
        first_name="Alice",
        last_name="Patient",
        date_of_birth=date(1992, 4, 15),
        phone="+1-555-0101",
        email="patient.one@example.com",
        preferred_language="en",
        address="100 Synthetic Way",
    )
    patient_b = Patient(
        patient_code="PAT-002",
        first_name="Bob",
        last_name="Second",
        preferred_language="es",
    )
    db_session.add_all([patient_a, patient_b])
    db_session.flush()

    journey = PatientJourney(
        patient_id=patient_a.id,
        current_stage=JourneyStage.ENQUIRY,
        status=JourneyStatus.ACTIVE,
        preferred_language="en",
    )
    db_session.add(journey)
    db_session.flush()

    slot_time = datetime.now(timezone.utc) + timedelta(days=1)
    appt_1 = Appointment(
        patient_id=patient_a.id,
        doctor_id=doctor.id,
        journey_id=journey.id,
        scheduled_at=slot_time,
        duration_minutes=30,
        status=AppointmentStatus.CONFIRMED,
        reason_for_visit="Routine checkup",
    )
    db_session.add(appt_1)
    db_session.flush()

    # Double booking the same doctor and time slot fails at DB level
    nested = db_session.begin_nested()
    appt_conflict = Appointment(
        patient_id=patient_b.id,
        doctor_id=doctor.id,
        scheduled_at=slot_time,
        status=AppointmentStatus.CONFIRMED,
    )
    db_session.add(appt_conflict)
    with pytest.raises(IntegrityError):
        db_session.flush()
    nested.rollback()

    # Cancelling the first appointment allows rebooking the same doctor and time slot
    appt_1.status = AppointmentStatus.CANCELLED
    db_session.flush()

    appt_2 = Appointment(
        patient_id=patient_b.id,
        doctor_id=doctor.id,
        scheduled_at=slot_time,
        status=AppointmentStatus.CONFIRMED,
    )
    db_session.add(appt_2)
    db_session.flush()

    reg = Registration(
        patient_id=patient_a.id,
        journey_id=journey.id,
        submitted_info={"consent_accepted": True, "emergency_contact": "Jane Doe"},
        verification_status=VerificationStatus.VERIFIED,
        verified_by_staff_id=staff.id,
        verified_at=datetime.now(timezone.utc),
    )
    db_session.add(reg)

    visit = Visit(
        patient_id=patient_b.id,
        appointment_id=appt_2.id,
        doctor_id=doctor.id,
        status=VisitStatus.CHECKED_IN,
    )
    db_session.add(visit)
    db_session.flush()

    queue_entry = QueueEntry(
        visit_id=visit.id,
        department_id=dept.id,
        queue_date=date.today(),
        queue_number=1,
        ticket_code="CARDIO-001",
        status=QueueStatus.WAITING,
    )
    discharge = Discharge(
        visit_id=visit.id,
        discharged_at=datetime.now(timezone.utc),
        approved_instructions="Rest and hydrate.",
        approval_status=DischargeApprovalStatus.APPROVED,
        approved_by_staff_id=doctor_user.id,
        approved_at=datetime.now(timezone.utc),
    )
    follow_up = FollowUp(
        patient_id=patient_b.id,
        visit_id=visit.id,
        scheduled_date=date.today() + timedelta(days=14),
        status=FollowUpStatus.SCHEDULED,
        notes="Follow-up in 2 weeks",
    )
    db_session.add_all([queue_entry, discharge, follow_up])
    db_session.flush()

    notification = Notification(
        patient_id=patient_b.id,
        follow_up_id=follow_up.id,
        notification_type=NotificationType.FOLLOW_UP_REMINDER,
        message="Reminder: Follow-up visit scheduled in 14 days.",
        scheduled_at=datetime.now(timezone.utc) + timedelta(days=13),
        delivery_status=DeliveryStatus.PENDING,
    )
    db_session.add(notification)
    db_session.commit()

    # Validate Pydantic schemas & confirm password_hash is never exposed
    user_read = UserRead.model_validate(staff)
    assert "password_hash" not in user_read.model_dump()
    assert PatientRead.model_validate(patient_a).patient_code == "PAT-001"
    assert DepartmentRead.model_validate(dept).code == "CARDIO"
    assert DoctorRead.model_validate(doctor).specialisation == "Cardiology"
    assert DoctorAvailabilityRead.model_validate(avail).slot_duration_minutes == 30
    assert PatientJourneyRead.model_validate(journey).current_stage == JourneyStage.ENQUIRY
    assert AppointmentRead.model_validate(appt_2).status == AppointmentStatus.CONFIRMED
    assert RegistrationRead.model_validate(reg).verification_status == VerificationStatus.VERIFIED
    assert VisitRead.model_validate(visit).status == VisitStatus.CHECKED_IN
    assert QueueEntryRead.model_validate(queue_entry).ticket_code == "CARDIO-001"
    assert (
        DischargeRead.model_validate(discharge).approval_status
        == DischargeApprovalStatus.APPROVED
    )
    assert FollowUpRead.model_validate(follow_up).status == FollowUpStatus.SCHEDULED
    assert NotificationRead.model_validate(notification).delivery_status == DeliveryStatus.PENDING

    # Schema validation rejects invalid availability window
    with pytest.raises(ValidationError):
        DoctorAvailabilityCreate(
            doctor_id=doctor.id,
            day_of_week=2,
            start_time=time(14, 0),
            end_time=time(12, 0),
        )
