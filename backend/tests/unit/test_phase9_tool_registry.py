from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tool_registry import ToolExecutionContext
from app.agent.tools import build_default_tool_registry
from app.core.exceptions import ForbiddenError
from app.core.security import hash_password
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User, UserRole
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import DepartmentService
from app.modules.discharge.models import DischargeApprovalStatus
from app.modules.discharge.schemas import DischargeApprovalRequest, DischargeCreate
from app.modules.discharge.service import DischargeService
from app.modules.doctors.schemas import DoctorAvailabilityCreate, DoctorCreate
from app.modules.doctors.service import DoctorService
from app.modules.patients.schemas import PatientCreate
from app.modules.patients.service import PatientService
from app.modules.queue.schemas import QueueEntryCreate
from app.modules.queue.service import QueueService

IST = ZoneInfo("Asia/Kolkata")  # availability windows are hospital wall-clock times

EXPECTED_TOOL_NAMES = {
    "search_doctors",
    "get_doctor_details",
    "get_doctor_availability",
    "check_available_slots",
    "create_pending_booking",
    "confirm_appointment_booking",
    "get_appointment_details",
    "get_patient_appointments",
    "reschedule_appointment",
    "cancel_appointment",
    "get_patient_profile",
    "update_patient_profile",
    "get_patient_journey",
    "get_registration_status",
    "submit_registration",
    "verify_registration",
    "check_in_patient",
    "get_queue_position",
    "get_estimated_wait_time",
    "get_discharge_information",
    "retrieve_approved_discharge_instructions",
    "get_followup_schedule",
    "schedule_followup",
    "get_patient_notifications",
    "mark_notification_read",
    "search_hospital_faq",
    "search_hospital_policies",
    "get_hospital_knowledge",
    # Phase 11 care coordination tools
    "match_symptoms_to_doctors",
    "lookup_doctor_profile",
    "get_released_lab_results",
    "get_my_prescriptions",
    "get_my_invoices",
    "get_unread_care_messages",
    "mark_care_messages_read",
    "list_my_care_tasks",
    "create_care_task",
    "reply_care_task",
    "request_prescription_refill",
}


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


def _seed_hospital_basics(db: Session):
    staff = _create_user(
        db,
        email="staff.phase2@hospital.local",
        role=UserRole.RECEPTIONIST,
        full_name="Reception Staff",
    )
    doctor_user = _create_user(
        db,
        email="dr.sharma@hospital.local",
        role=UserRole.DOCTOR,
        full_name="Dr. Sharma",
    )
    patient_user_a = _create_user(
        db,
        email="patient.a@example.com",
        role=UserRole.PATIENT,
        full_name="Aarav Verma",
    )
    patient_user_b = _create_user(
        db,
        email="patient.b@example.com",
        role=UserRole.PATIENT,
        full_name="Meera Nair",
    )

    patient_a = PatientService.create_profile(
        db,
        actor=patient_user_a,
        payload=PatientCreate(
            first_name="Aarav",
            last_name="Verma",
            preferred_language="en",
            phone="+91-9000000001",
        ),
    )
    patient_b = PatientService.create_profile(
        db,
        actor=patient_user_b,
        payload=PatientCreate(
            first_name="Meera",
            last_name="Nair",
            preferred_language="hi",
            phone="+91-9000000002",
        ),
    )

    dept = DepartmentService.create_department(
        db,
        payload=DepartmentCreate(
            code="CARD",
            name="Cardiology",
            description="Heart and vascular clinic",
            floor_location="Level 2, Wing B",
        ),
    )
    doctor = DoctorService.create_doctor(
        db,
        payload=DoctorCreate(
            doctor_code="DOC-SHARMA",
            user_id=doctor_user.id,
            department_id=dept.id,
            full_name="Dr. Sharma",
            specialisation="Cardiology",
        ),
    )

    target_day = date(2026, 12, 18)  # Friday (weekday == 4)
    DoctorService.add_availability(
        db,
        doctor_id=doctor.id,
        payload=DoctorAvailabilityCreate(
            doctor_id=doctor.id,
            day_of_week=target_day.weekday(),
            start_time=time(10, 0),
            end_time=time(13, 0),
            slot_duration_minutes=60,
        ),
    )

    return {
        "staff": staff,
        "doctor_user": doctor_user,
        "patient_user_a": patient_user_a,
        "patient_user_b": patient_user_b,
        "patient_a": patient_a,
        "patient_b": patient_b,
        "dept": dept,
        "doctor": doctor,
        "target_day": target_day,
    }


def test_registry_exports_complete_toolset_and_filters_by_role() -> None:
    registry = build_default_tool_registry()
    registered_names = {t.name for t in registry.list_tools()}
    assert registered_names == EXPECTED_TOOL_NAMES

    patient_schemas = registry.openai_tools_for_role(UserRole.PATIENT)
    patient_names = {item["function"]["name"] for item in patient_schemas}
    assert "verify_registration" not in patient_names
    assert "schedule_followup" not in patient_names
    assert "confirm_appointment_booking" in patient_names

    staff_schemas = registry.openai_tools_for_role(UserRole.RECEPTIONIST)
    staff_names = {item["function"]["name"] for item in staff_schemas}
    assert {"verify_registration", "schedule_followup"}.issubset(staff_names)


def test_tool_registry_rbac_confirmation_and_cross_patient_isolation(
    db_session: Session,
) -> None:
    env = _seed_hospital_basics(db_session)
    registry = build_default_tool_registry()
    patient_a_ctx = ToolExecutionContext(db=db_session, actor=env["patient_user_a"])
    patient_b_ctx = ToolExecutionContext(db=db_session, actor=env["patient_user_b"])

    # Staff-only tools must reject patients unconditionally.
    with pytest.raises(ForbiddenError):
        registry.execute(
            "verify_registration",
            raw_args={
                "registration_id": str(env["patient_a"].id),
                "verification_status": "verified",
            },
            ctx=patient_a_ctx,
        )

    with pytest.raises(ForbiddenError):
        registry.execute(
            "schedule_followup",
            raw_args={
                "patient_id": str(env["patient_a"].id),
                "visit_id": str(env["doctor"].id),
                "scheduled_date": "2026-12-25",
            },
            ctx=patient_a_ctx,
        )

    # Confirmation-required tools must fail closed without explicit_approval_granted=True.
    slot_iso = datetime(2026, 12, 18, 11, 0, tzinfo=IST).isoformat()
    with pytest.raises(ForbiddenError):
        registry.execute(
            "confirm_appointment_booking",
            raw_args={
                "doctor_id": str(env["doctor"].id),
                "scheduled_at": slot_iso,
            },
            ctx=patient_a_ctx,
        )

    # Scenario J: Cross-patient profile / appointment isolation must reject patient B reading A.
    with pytest.raises(ForbiddenError):
        registry.execute(
            "get_patient_profile",
            raw_args={"patient_id": str(env["patient_a"].id)},
            ctx=patient_b_ctx,
        )

    with pytest.raises(ForbiddenError):
        registry.execute(
            "get_patient_appointments",
            raw_args={"patient_id": str(env["patient_a"].id)},
            ctx=patient_b_ctx,
        )


def test_appointment_booking_lifecycle_idempotency_and_alternatives(
    db_session: Session,
) -> None:
    env = _seed_hospital_basics(db_session)
    registry = build_default_tool_registry()
    ctx = ToolExecutionContext(db=db_session, actor=env["patient_user_a"])
    approved_ctx = ToolExecutionContext(
        db=db_session,
        actor=env["patient_user_a"],
        explicit_approval_granted=True,
    )

    docs_res = registry.execute(
        "search_doctors",
        raw_args={"specialisation_or_department": "Cardiology", "doctor_name": "Sharma"},
        ctx=ctx,
    )
    assert docs_res.success is True
    assert docs_res.data["count"] == 1
    doc_id = docs_res.data["doctors"][0]["doctor_id"]

    details_res = registry.execute(
        "get_doctor_details",
        raw_args={"doctor_id": doc_id},
        ctx=ctx,
    )
    assert details_res.data["floor_location"] == "Level 2, Wing B"

    avail_res = registry.execute(
        "get_doctor_availability",
        raw_args={"doctor_id": doc_id},
        ctx=ctx,
    )
    assert len(avail_res.data["windows"]) == 1

    slots_res = registry.execute(
        "check_available_slots",
        raw_args={"target_date": "2026-12-18", "doctor_id": doc_id},
        ctx=ctx,
    )
    assert slots_res.data["count"] == 3

    target_slot = datetime(2026, 12, 18, 11, 0, tzinfo=IST).isoformat()
    pending_res = registry.execute(
        "create_pending_booking",
        raw_args={"doctor_id": doc_id, "scheduled_at": target_slot},
        ctx=ctx,
    )
    assert pending_res.success is True
    assert pending_res.requires_confirmation is True
    assert pending_res.pending_action["action_type"] == "BOOK_APPOINTMENT"
    assert db_session.scalars(select(Appointment)).all() == []

    # Confirm with explicit approval -> writes appointment & advances journey.
    book_res = registry.execute(
        "confirm_appointment_booking",
        raw_args={"doctor_id": doc_id, "scheduled_at": target_slot},
        ctx=approved_ctx,
    )
    assert book_res.success is True
    assert book_res.data["already_confirmed"] is False
    appt_id = book_res.data["appointment"]["appointment_id"]

    # Scenario G: repeating confirmation must be idempotent and never create a duplicate.
    repeat_res = registry.execute(
        "confirm_appointment_booking",
        raw_args={"doctor_id": doc_id, "scheduled_at": target_slot},
        ctx=approved_ctx,
    )
    assert repeat_res.success is True
    assert repeat_res.data["already_confirmed"] is True
    assert repeat_res.data["appointment"]["appointment_id"] == appt_id
    assert len(db_session.scalars(select(Appointment)).all()) == 1

    # Another patient requesting the now-taken 11:00 slot receives real alternative slots.
    patient_b_ctx = ToolExecutionContext(db=db_session, actor=env["patient_user_b"])
    unavail_res = registry.execute(
        "create_pending_booking",
        raw_args={"doctor_id": doc_id, "scheduled_at": target_slot},
        ctx=patient_b_ctx,
    )
    assert unavail_res.data["slot_available"] is False
    assert len(unavail_res.data["alternative_slots"]) == 2

    # Reschedule to 12:00 then cancel with explicit confirmation.
    resched_slot = datetime(2026, 12, 18, 12, 0, tzinfo=IST).isoformat()
    resched_res = registry.execute(
        "reschedule_appointment",
        raw_args={"appointment_id": appt_id, "new_scheduled_at": resched_slot},
        ctx=approved_ctx,
    )
    assert resched_res.success is True
    new_appt_id = resched_res.data["appointment"]["appointment_id"]

    cancel_res = registry.execute(
        "cancel_appointment",
        raw_args={"appointment_id": new_appt_id},
        ctx=approved_ctx,
    )
    assert cancel_res.success is True
    assert cancel_res.data["appointment"]["status"] == "cancelled"

    # Invalid input yields structured ValidationError result instead of crashing.
    bad_res = registry.execute(
        "check_available_slots",
        raw_args={"target_date": "not-a-valid-date"},
        ctx=ctx,
    )
    assert bad_res.success is False
    assert bad_res.error_type == "ValidationError"


def test_journey_registration_queue_discharge_followup_and_knowledge_tools(
    db_session: Session,
) -> None:
    env = _seed_hospital_basics(db_session)
    registry = build_default_tool_registry()
    patient_ctx = ToolExecutionContext(
        db=db_session, actor=env["patient_user_a"], requested_language="hi"
    )
    approved_patient_ctx = ToolExecutionContext(
        db=db_session,
        actor=env["patient_user_a"],
        requested_language="hi",
        explicit_approval_granted=True,
    )
    staff_ctx = ToolExecutionContext(db=db_session, actor=env["staff"])
    doctor_ctx = ToolExecutionContext(db=db_session, actor=env["doctor_user"])

    # Book an appointment first to initialize journey -> submit registration -> verify -> check-in.
    slot_iso = datetime(2026, 12, 18, 10, 0, tzinfo=IST).isoformat()
    book_res = registry.execute(
        "confirm_appointment_booking",
        raw_args={"doctor_id": str(env["doctor"].id), "scheduled_at": slot_iso},
        ctx=approved_patient_ctx,
    )
    appt_id = book_res.data["appointment"]["appointment_id"]
    journey_id = book_res.data["appointment"]["journey_id"]

    reg_submit = registry.execute(
        "submit_registration",
        raw_args={"journey_id": journey_id, "submitted_info": {"id_type": "Aadhaar"}},
        ctx=approved_patient_ctx,
    )
    reg_id = reg_submit.data["registration_id"]

    reg_verify = registry.execute(
        "verify_registration",
        raw_args={"registration_id": reg_id, "verification_status": "verified"},
        ctx=staff_ctx,
    )
    assert reg_verify.data["verification_status"] == "verified"

    checkin = registry.execute(
        "check_in_patient",
        raw_args={"appointment_id": appt_id, "journey_id": journey_id},
        ctx=approved_patient_ctx,
    )
    visit_id = checkin.data["visit_id"]

    QueueService.create_queue_entry(
        db_session,
        payload=QueueEntryCreate(
            visit_id=UUID(visit_id),
            department_id=env["dept"].id,
            queue_date=date.today(),
        ),
        actor=env["staff"],
    )

    q_pos = registry.execute("get_queue_position", raw_args={"visit_id": visit_id}, ctx=patient_ctx)
    assert q_pos.data["found"] is True
    assert q_pos.data["wait_time_is_synthetic_estimate"] is True

    wait_est = registry.execute(
        "get_estimated_wait_time", raw_args={"visit_id": visit_id}, ctx=patient_ctx
    )
    assert wait_est.data["found"] is True
    assert wait_est.data["estimated_wait_minutes"] == q_pos.data["estimated_wait_minutes"]

    # Discharge clinical safety: draft instructions must not be exposed;
    # approved English shows clinical_notice when 'hi' lacks approved translation.
    discharge = DischargeService.create_discharge(
        db_session,
        payload=DischargeCreate(
            visit_id=UUID(visit_id),
            approved_instructions="Rest for 48 hours and drink plenty of fluids.",
            source_language="en",
        ),
        actor=env["doctor_user"],
    )
    unapproved = registry.execute(
        "retrieve_approved_discharge_instructions",
        raw_args={"visit_id": visit_id, "requested_language": "hi"},
        ctx=patient_ctx,
    )
    assert unapproved.data["is_clinically_approved"] is False
    assert unapproved.data["instructions_text"] is None

    DischargeService.approve_discharge(
        db_session,
        discharge_id=discharge.id,
        staff_user=env["doctor_user"],
        payload=DischargeApprovalRequest(approval_status=DischargeApprovalStatus.APPROVED),
    )
    approved_hi = registry.execute(
        "retrieve_approved_discharge_instructions",
        raw_args={"visit_id": visit_id, "requested_language": "hi"},
        ctx=patient_ctx,
    )
    assert approved_hi.data["is_clinically_approved"] is True
    assert approved_hi.data["translation_approved"] is False
    assert "Rest for 48 hours" in approved_hi.data["instructions_text"]
    assert approved_hi.data["clinical_notice"]

    # Staff schedules follow-up -> patient lists follow-up + notifications -> marks one read.
    followup_res = registry.execute(
        "schedule_followup",
        raw_args={
            "patient_id": str(env["patient_a"].id),
            "visit_id": visit_id,
            "scheduled_date": (date.today() + timedelta(days=7)).isoformat(),
            "notes": "Bring blood pressure log.",
        },
        ctx=doctor_ctx,
    )
    assert followup_res.success is True

    fu_list = registry.execute("get_followup_schedule", raw_args={}, ctx=patient_ctx)
    assert fu_list.data["count"] == 1

    notif_res = registry.execute("get_patient_notifications", raw_args={}, ctx=patient_ctx)
    assert notif_res.data["count"] >= 1
    first_notif_id = notif_res.data["notifications"][0]["notification_id"]
    mark_res = registry.execute(
        "mark_notification_read", raw_args={"notification_id": first_notif_id}, ctx=patient_ctx
    )
    assert mark_res.data["is_read"] is True

    # Knowledge base RAG tools return grounded seeded citations.
    faq_res = registry.execute(
        "search_hospital_faq",
        raw_args={"query": "visiting hours and documents required for registration"},
        ctx=patient_ctx,
    )
    assert faq_res.success is True
    assert faq_res.data["sufficient_evidence"] is True
    assert len(faq_res.data["citations"]) >= 1

    policy_res = registry.execute(
        "search_hospital_policies",
        raw_args={"query": "appointment cancellation and follow-up policy"},
        ctx=patient_ctx,
    )
    assert policy_res.success is True
    assert policy_res.data["sufficient_evidence"] is True

    # Journey lookup reflects FOLLOW_UP stage after scheduled follow-up.
    journey_res = registry.execute("get_patient_journey", raw_args={}, ctx=patient_ctx)
    assert journey_res.data["found"] is True
    assert journey_res.data["current_stage"] == "FOLLOW_UP"
