from datetime import date, time, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStage, PatientJourney
from app.modules.patients.models import Patient


def _bootstrap_journey_world(client: TestClient, db_session: Session):
    admin = User(
        email="admin.p8@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin P8",
        role=UserRole.ADMIN,
    )
    doctor_user = User(
        email="doc.p8@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Dr. Rao",
        role=UserRole.DOCTOR,
    )
    db_session.add_all([admin, doctor_user])
    db_session.commit()

    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.p8@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    doc_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "doc.p8@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    doc_h = {"Authorization": f"Bearer {doc_tok}"}

    dept = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "GEN", "name": "General Medicine"}
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-P8",
            "user_id": str(doctor_user.id),
            "department_id": dept["id"],
            "full_name": "Dr. Rao",
            "specialisation": "General Medicine",
        },
    ).json()
    target_day = date.today() + timedelta(days=3)
    client.post(
        f"/api/v1/doctors/{doc['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc["id"],
            "day_of_week": target_day.weekday(),
            "start_time": time(9, 0).isoformat(),
            "end_time": time(12, 0).isoformat(),
            "slot_duration_minutes": 30,
        },
    )

    p_tok = client.post(
        "/api/v1/auth/register",
        json={
            "email": "patient.p8@example.com",
            "password": "Password123!",
            "full_name": "Rohan Nair",
        },
    ).json()["access_token"]
    p_h = {"Authorization": f"Bearer {p_tok}"}
    patient = client.post(
        "/api/v1/patients",
        headers=p_h,
        json={
            "first_name": "Rohan",
            "last_name": "Nair",
            "phone": "+919876500001",
            "preferred_language": "en",
        },
    ).json()
    journey = client.post("/api/v1/journeys", headers=p_h, json={}).json()
    return {
        "admin_h": admin_h,
        "doc_h": doc_h,
        "p_h": p_h,
        "patient_id": patient["id"],
        "journey_id": journey["id"],
        "department": dept,
        "doctor": doc,
        "target_day": target_day,
    }


def test_agent_registration_checkin_profile_and_notifications(
    client: TestClient, db_session: Session
) -> None:
    world = _bootstrap_journey_world(client, db_session)
    p_h = world["p_h"]
    admin_h = world["admin_h"]
    doc_id = world["doctor"]["id"]
    j_id = world["journey_id"]

    # Create confirmed appointment so check-in and notifications exist on the journey.
    slots = client.get(
        f"/api/v1/appointments/slots?target_date={world['target_day'].isoformat()}&doctor_id={doc_id}",
        headers=p_h,
    ).json()
    appt = client.post(
        "/api/v1/appointments",
        headers=p_h,
        json={
            "doctor_id": doc_id,
            "journey_id": j_id,
            "scheduled_at": slots[0]["scheduled_at"],
            "reason_for_visit": "Fever follow-up",
        },
    )
    assert appt.status_code == 201

    conv = client.post(
        "/api/v1/assistant/conversations",
        headers=p_h,
        json={"journey_id": j_id, "language": "en"},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    # 1. Check notifications via conversational agent (appointment confirmation exists).
    notif_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Show my notifications and reminders", "language": "en"},
    )
    assert notif_turn.status_code == 201
    tools_used = [t["tool"] for t in notif_turn.json()["assistant_message"]["tool_results_json"]]
    assert "get_patient_notifications" in tools_used

    # 2. Try hospital check-in BEFORE registration is verified -> policy blocks check-in.
    blocked_checkin = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Please check me in for my visit now", "language": "en"},
    )
    assert blocked_checkin.status_code == 201
    assert "verified by staff" in blocked_checkin.json()["assistant_message"]["content"].lower()
    assert blocked_checkin.json()["assistant_message"]["action_proposal"] is None

    # 3. Voice-style registration: slot-fill, read back, explicit yes AND the patient's own
    #    consent statement, then submit through the registration tool.
    def say(text: str) -> dict:
        res = client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            headers=p_h,
            json={"content": text, "language": "en"},
        )
        assert res.status_code == 201
        return res.json()["assistant_message"]

    reg_stage = say("Please submit my hospital registration with ID: PASS-9981")
    assert reg_stage["action_proposal"] is None  # conversational flow, no consent shortcut
    assert "emergency" in reg_stage["content"].lower()
    say("Ravi Kumar")
    say("9876543210")
    readback = say("self pay")
    assert "I consent" in readback["content"]
    assert client.get("/api/v1/registrations", headers=p_h).json() == []
    reg_confirm = say("Yes, I consent")
    assert "submitted" in reg_confirm["content"].lower()

    regs = client.get("/api/v1/registrations", headers=p_h).json()
    assert len(regs) == 1
    reg_id = regs[0]["id"]
    assert regs[0]["submitted_info"]["id_reference"] == "PASS-9981"

    # Staff verifies registration so patient is cleared to check in.
    verify_res = client.post(
        f"/api/v1/registrations/{reg_id}/verify",
        headers=admin_h,
        json={"verification_status": "verified"},
    )
    assert verify_res.status_code == 200

    # 4. Stage CHECK_IN_VISIT proposal now that registration is verified -> confirm -> VISIT stage.
    checkin_stage = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Please check me in for my visit", "language": "en"},
    )
    assert checkin_stage.status_code == 201
    chk_prop = checkin_stage.json()["assistant_message"]["action_proposal"]
    assert chk_prop is not None
    assert chk_prop["action_type"] == "CHECK_IN_VISIT"

    chk_confirm = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Confirm", "language": "en"},
    )
    assert chk_confirm.status_code == 201
    assert "checked in" in chk_confirm.json()["assistant_message"]["content"].lower()

    journey_row = db_session.scalar(
        select(PatientJourney).where(PatientJourney.patient_id == UUID(world["patient_id"]))
    )
    assert journey_row is not None
    assert journey_row.current_stage == JourneyStage.VISIT

    # 5. Stage and confirm profile update (phone).
    profile_stage = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Update my phone to +919988776655", "language": "en"},
    )
    assert profile_stage.status_code == 201
    prof_prop = profile_stage.json()["assistant_message"]["action_proposal"]
    assert prof_prop is not None
    assert prof_prop["action_type"] == "UPDATE_PATIENT_PROFILE"

    prof_confirm = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "Confirm", "language": "en"},
    )
    assert prof_confirm.status_code == 201

    db_session.expire_all()
    updated_patient = db_session.scalar(
        select(Patient).where(Patient.id == UUID(world["patient_id"]))
    )
    assert updated_patient is not None
    assert updated_patient.phone == "+919988776655"


def test_agent_visit_discharge_and_followup_read_tools(
    client: TestClient, db_session: Session
) -> None:
    world = _bootstrap_journey_world(client, db_session)
    p_h = world["p_h"]
    admin_h = world["admin_h"]
    doc_h = world["doc_h"]
    doc_id = world["doctor"]["id"]
    dept_id = world["department"]["id"]
    j_id = world["journey_id"]

    # Create appointment -> register -> verify -> check-in -> queue -> discharge -> follow-up.
    slots = client.get(
        f"/api/v1/appointments/slots?target_date={world['target_day'].isoformat()}&doctor_id={doc_id}",
        headers=p_h,
    ).json()
    appt = client.post(
        "/api/v1/appointments",
        headers=p_h,
        json={
            "doctor_id": doc_id,
            "journey_id": j_id,
            "scheduled_at": slots[0]["scheduled_at"],
        },
    ).json()
    reg = client.post(
        "/api/v1/registrations",
        headers=p_h,
        json={"journey_id": j_id, "submitted_info": {"id_type": "ID"}},
    ).json()
    client.post(
        f"/api/v1/registrations/{reg['id']}/verify",
        headers=admin_h,
        json={"verification_status": "verified"},
    )
    visit = client.post(
        "/api/v1/visits/check-in",
        headers=admin_h,
        json={
            "patient_id": world["patient_id"],
            "appointment_id": appt["id"],
            "journey_id": j_id,
        },
    ).json()
    q_entry = client.post(
        "/api/v1/queue/entries",
        headers=admin_h,
        json={"visit_id": visit["id"], "department_id": dept_id},
    ).json()

    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=p_h,
        json={"journey_id": j_id, "language": "en"},
    ).json()["id"]

    # Check queue position via agent while WAITING.
    q_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "What is my queue position?", "language": "en"},
    )
    assert q_turn.status_code == 201
    assert "GEN-001" in q_turn.json()["assistant_message"]["content"]

    # Complete queue entry -> create & approve discharge -> schedule follow-up.
    client.post(f"/api/v1/queue/department/{dept_id}/call-next", headers=admin_h)
    client.patch(
        f"/api/v1/queue/entries/{q_entry['id']}/status",
        headers=admin_h,
        json={"status": "serving"},
    )
    client.patch(
        f"/api/v1/queue/entries/{q_entry['id']}/status",
        headers=admin_h,
        json={"status": "completed"},
    )
    discharge = client.post(
        "/api/v1/discharge",
        headers=doc_h,
        json={
            "visit_id": visit["id"],
            "approved_instructions": "Rest well, hydrate, and return if symptoms recur.",
        },
    ).json()
    client.post(
        f"/api/v1/discharge/{discharge['id']}/approve",
        headers=doc_h,
        json={"approval_status": "approved"},
    )
    fu_day = (date.today() + timedelta(days=7)).isoformat()
    client.post(
        "/api/v1/follow-ups",
        headers=doc_h,
        json={
            "patient_id": world["patient_id"],
            "visit_id": visit["id"],
            "scheduled_date": fu_day,
            "notes": "Bring blood report",
        },
    )

    dis_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "What are my discharge instructions?", "language": "en"},
    )
    assert dis_turn.status_code == 201
    assert "hydrate" in dis_turn.json()["assistant_message"]["content"].lower()

    fu_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=p_h,
        json={"content": "When is my follow-up?", "language": "en"},
    )
    assert fu_turn.status_code == 201
    assert fu_day in fu_turn.json()["assistant_message"]["content"]
