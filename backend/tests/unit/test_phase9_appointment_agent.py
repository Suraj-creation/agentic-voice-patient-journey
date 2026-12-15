from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.entities import resolve_booking_entities
from app.core.security import hash_password
from app.modules.ai_assistant.models import AIActionProposal, ProposalStatus
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.appointments.models import Appointment
from app.modules.appointments.schemas import AppointmentCreate
from app.modules.appointments.service import AppointmentService
from app.modules.auth.models import User, UserRole
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import DepartmentService
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate
from app.modules.doctors.service import DoctorService
from app.modules.patients.schemas import PatientCreate
from app.modules.patients.service import PatientService


def _create_user(db: Session, *, email: str, role: UserRole, full_name: str) -> User:
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password("StrongPass123!"),
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _seed_booking_env(db: Session):
    staff = _create_user(
        db,
        email="recept.agent3@hospital.local",
        role=UserRole.RECEPTIONIST,
        full_name="Reception Agent",
    )
    patient_user_a = _create_user(
        db,
        email="pat.a3@example.com",
        role=UserRole.PATIENT,
        full_name="Rohan Kapoor",
    )
    patient_user_b = _create_user(
        db,
        email="pat.b3@example.com",
        role=UserRole.PATIENT,
        full_name="Sneha Iyer",
    )
    PatientService.create_profile(
        db,
        actor=patient_user_a,
        payload=PatientCreate(first_name="Rohan", last_name="Kapoor", preferred_language="en"),
    )
    PatientService.create_profile(
        db,
        actor=patient_user_b,
        payload=PatientCreate(first_name="Sneha", last_name="Iyer", preferred_language="en"),
    )

    cardio = DepartmentService.create_department(
        db, payload=DepartmentCreate(code="CARD", name="Cardiology")
    )
    neuro = DepartmentService.create_department(
        db, payload=DepartmentCreate(code="NEUR", name="Neurology")
    )
    dr_sharma = DoctorService.create_doctor(
        db,
        payload=DoctorCreate(
            doctor_code="DOC-SH1",
            department_id=cardio.id,
            full_name="Dr. Sharma",
            specialisation="Cardiology",
        ),
    )
    dr_rao = DoctorService.create_doctor(
        db,
        payload=DoctorCreate(
            doctor_code="DOC-RAO1",
            department_id=neuro.id,
            full_name="Dr. Rao",
            specialisation="Neurology",
        ),
    )

    friday = date(2026, 12, 18)
    saturday = date(2026, 12, 19)
    for target in (friday, saturday):
        DoctorService.add_availability(
            db,
            doctor_id=dr_sharma.id,
            payload=DoctorAvailabilityCreate(
                doctor_id=dr_sharma.id,
                day_of_week=target.weekday(),
                start_time=time(10, 0),
                end_time=time(13, 0),
                slot_duration_minutes=60,
            ),
        )
    DoctorService.add_availability(
        db,
        doctor_id=dr_rao.id,
        payload=DoctorAvailabilityCreate(
            doctor_id=dr_rao.id,
            day_of_week=friday.weekday(),
            start_time=time(10, 0),
            end_time=time(13, 0),
            slot_duration_minutes=60,
        ),
    )

    return {
        "staff": staff,
        "patient_user_a": patient_user_a,
        "patient_user_b": patient_user_b,
        "dr_sharma": dr_sharma,
        "dr_rao": dr_rao,
        "friday": friday,
    }


def test_asia_kolkata_entity_resolution() -> None:
    ref_ist = datetime(2026, 12, 14, 22, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    res1 = resolve_booking_entities(
        "Book an appointment with Dr. Sharma on 18 December at 11 AM.",
        timezone_name="Asia/Kolkata",
        reference_now=ref_ist,
    )
    assert res1.doctor_name == "Dr. Sharma"
    assert res1.preferred_date == date(2026, 12, 18)
    assert res1.preferred_time == "11:00"

    res_tmrw = resolve_booking_entities(
        "Find a cardiologist for tomorrow morning",
        timezone_name="Asia/Kolkata",
        reference_now=ref_ist,
    )
    assert res_tmrw.department_or_specialisation == "Cardiology"
    assert res_tmrw.preferred_date == date(2026, 12, 15)
    assert res_tmrw.time_window == ("08:00", "12:00")

    res_pm = resolve_booking_entities(
        "Switch to 3 PM on Dec 19",
        timezone_name="Asia/Kolkata",
        reference_now=ref_ist,
    )
    assert res_pm.preferred_date == date(2026, 12, 19)
    assert res_pm.preferred_time == "15:00"


def test_scenario_a_c_g_available_multiturn_confirm_and_idempotency(
    db_session: Session,
) -> None:
    env = _seed_booking_env(db_session)
    provider = MockLLMProvider()
    ref_ist = datetime(2026, 12, 14, 22, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    conv = AssistantOrchestrator.create_or_resume_conversation(
        db_session, actor=env["patient_user_a"], language="en"
    )

    # Scenario C Turn 1: Incomplete request asks for doctor
    _c, _u1, r1 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Book an appointment.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "what is the visit for" in r1.content.lower()

    # Scenario C Turn 2: Patient names doctor -> agent resolves Dr. Sharma & asks date/time
    _c, _u2, r2 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Dr. Sharma.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "date and time" in r2.content.lower()
    assert db_session.scalars(select(Appointment)).all() == []

    # Scenario C Turn 3 + Scenario A: Patient gives date & time -> checks slot & asks confirm
    _c, _u3, r3 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="18 December at 11 AM.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "Dr. Sharma is available on Friday, 18 December at 11:00 AM" in r3.content
    assert "yes, book it" in r3.content.lower()
    assert r3.action_proposal is not None
    assert r3.action_proposal.status == ProposalStatus.PENDING
    assert db_session.scalars(select(Appointment)).all() == []

    # Scenario H: Ambiguous question while pending must NOT confirm booking
    _c, _u_amb, r_amb = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Wait, is Dr. Sharma available?",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "yes, book it" in r_amb.content.lower()
    assert db_session.scalars(select(Appointment)).all() == []

    # Patient explicitly confirms via natural language -> executes booking once
    _c, _u4, r4 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Yes, book it.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "confirmed" in r4.content.lower()
    appts = db_session.scalars(select(Appointment)).all()
    assert len(appts) == 1
    # 11:00 IST is stored as a real UTC instant (05:30Z).
    assert appts[0].scheduled_at.replace(tzinfo=timezone.utc) == datetime(
        2026, 12, 18, 5, 30, tzinfo=timezone.utc
    )

    # Scenario G: Repeating confirmation text never creates a second appointment
    _c, _u5, r5 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Yes, book it.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert len(db_session.scalars(select(Appointment)).all()) == 1
    assert r5.content


def test_scenario_b_d_e_f_unavailable_change_decline_and_race_recovery(
    db_session: Session,
) -> None:
    env = _seed_booking_env(db_session)
    provider = MockLLMProvider()
    ref_ist = datetime(2026, 12, 14, 22, 0, tzinfo=ZoneInfo("Asia/Kolkata"))

    # Pre-book 11 AM on Dec 18 with Patient B so 11 AM is unavailable for Patient A
    AppointmentService.book_appointment(
        db_session,
        actor=env["patient_user_b"],
        payload=AppointmentCreate(
            doctor_id=env["dr_sharma"].id,
            scheduled_at=datetime(2026, 12, 18, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        ),
    )

    conv = AssistantOrchestrator.create_or_resume_conversation(
        db_session, actor=env["patient_user_a"], language="en"
    )

    # Scenario B: Requested 11 AM is unavailable -> retrieves real alternatives (10:00, 12:00)
    _c, _u1, r1 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Book an appointment with Dr. Sharma on 18 December at 11 AM.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "unavailable" in r1.content.lower()
    assert "10:00" in r1.content and "12:00" in r1.content
    assert r1.action_proposal is None

    # Patient selects alternative 10 AM -> creates pending confirmation
    _c, _u2, r2 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="10 AM",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert r2.action_proposal is not None
    assert "10:00 AM" in r2.content

    # Scenario D: Patient changes mind to Dr. Rao at 12 PM -> expires old & stages new proposal
    _c, _u3, r3 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Actually switch to Dr. Rao on 18 December at 12 PM",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "Dr. Rao is available" in r3.content
    assert r3.action_proposal is not None

    # Scenario E: Patient declines -> marks proposal rejected & does NOT create appointment for A
    _c, _u4, r4 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="No, cancel",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert "did not schedule" in r4.content.lower()
    a_appts = AppointmentService.list_for_actor(db_session, actor=env["patient_user_a"])
    assert a_appts == []

    # Scenario F: Slot becomes unavailable right before confirmation -> reports failure & alts
    _c, _u5, r5 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Book Dr. Sharma on 18 December at 12 PM.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    assert r5.action_proposal is not None

    # Someone else books Dr. Sharma 12 PM while Patient A hasn't confirmed yet
    AppointmentService.book_appointment(
        db_session,
        actor=env["patient_user_b"],
        payload=AppointmentCreate(
            doctor_id=env["dr_sharma"].id,
            scheduled_at=datetime(2026, 12, 18, 12, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        ),
    )

    _c, _u6, r6 = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=conv.id,
        actor=env["patient_user_a"],
        content="Yes, book it.",
        llm_provider=provider,
        reference_now=ref_ist,
    )
    err_lower = r6.content.lower()
    assert "already has an active booking" in err_lower or "no longer available" in err_lower
    assert "10:00 AM" in r6.content
    assert db_session.get(AIActionProposal, r5.action_proposal.id).status == ProposalStatus.FAILED
    assert AppointmentService.list_for_actor(db_session, actor=env["patient_user_a"]) == []
