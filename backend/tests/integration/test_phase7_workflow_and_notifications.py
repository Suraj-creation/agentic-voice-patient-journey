from datetime import date, time, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.auth.models import User, UserRole
from app.modules.notifications.models import DeliveryStatus, Notification
from app.modules.notifications.service import NotificationService


def test_workflow_queue_wait_times_discharge_followups_notifications_and_rbac(
    client: TestClient, db_session: Session
) -> None:
    admin = User(
        email="admin.wf@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin Workflow",
        role=UserRole.ADMIN,
    )
    receptionist = User(
        email="recept.wf@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Sam Receptionist",
        role=UserRole.RECEPTIONIST,
    )
    doctor_user = User(
        email="doctor.wf@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Dr. Maya Kapoor",
        role=UserRole.DOCTOR,
    )
    db_session.add_all([admin, receptionist, doctor_user])
    db_session.commit()

    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.wf@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    rec_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "recept.wf@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    doc_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "doctor.wf@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]

    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    rec_h = {"Authorization": f"Bearer {rec_tok}"}
    doc_h = {"Authorization": f"Bearer {doc_tok}"}

    # Department + Doctor + Availability
    dept = client.post(
        "/api/v1/departments",
        headers=admin_h,
        json={"code": "CARDIO", "name": "Cardiology"},
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-WF1",
            "user_id": str(doctor_user.id),
            "department_id": dept["id"],
            "full_name": "Dr. Maya Kapoor",
            "specialisation": "Cardiology",
        },
    ).json()
    appt_day = date.today() + timedelta(days=3)
    client.post(
        f"/api/v1/doctors/{doc['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc["id"],
            "day_of_week": appt_day.weekday(),
            "start_time": time(9, 0).isoformat(),
            "end_time": time(12, 0).isoformat(),
            "slot_duration_minutes": 30,
        },
    )

    # Register two patients (Alice & Bob)
    tok_a = client.post(
        "/api/v1/auth/register",
        json={"email": "alice.wf@example.com", "password": "Password123!", "full_name": "Alice WF"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/v1/auth/register",
        json={"email": "bob.wf@example.com", "password": "Password123!", "full_name": "Bob WF"},
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {tok_a}"}
    bob_h = {"Authorization": f"Bearer {tok_b}"}

    p_alice = client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={"first_name": "Alice", "last_name": "WF", "preferred_language": "en"},
    ).json()
    p_bob = client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "WF", "preferred_language": "en"},
    ).json()

    journey = client.post("/api/v1/journeys", headers=alice_h, json={}).json()
    j_id = journey["id"]

    # 1. Booking triggers appointment_confirmation + scheduled appointment_reminder
    slots = client.get(
        f"/api/v1/appointments/slots?target_date={appt_day.isoformat()}&doctor_id={doc['id']}",
        headers=alice_h,
    ).json()
    assert len(slots) >= 2
    appt_a = client.post(
        "/api/v1/appointments",
        headers=alice_h,
        json={
            "doctor_id": doc["id"],
            "journey_id": j_id,
            "scheduled_at": slots[0]["scheduled_at"],
            "reason_for_visit": "Routine cardiology review",
        },
    ).json()

    notifs_after_book = client.get("/api/v1/notifications", headers=alice_h).json()
    types_after_book = {n["notification_type"] for n in notifs_after_book}
    assert "appointment_confirmation" in types_after_book
    assert "appointment_reminder" in types_after_book

    # 2. Registration verification triggers registration_update notification
    reg = client.post(
        "/api/v1/registrations",
        headers=alice_h,
        json={"journey_id": j_id, "submitted_info": {"consent_accepted": True}},
    ).json()
    client.post(
        f"/api/v1/registrations/{reg['id']}/verify",
        headers=rec_h,
        json={"verification_status": "verified"},
    )
    notifs_after_reg = client.get("/api/v1/notifications", headers=alice_h).json()
    assert any(n["notification_type"] == "registration_update" for n in notifs_after_reg)

    # 3. Check-in + Staff Queue controls + Simulated Wait Time + RBAC checks
    visit_a = client.post(
        "/api/v1/visits/check-in",
        headers=rec_h,
        json={"patient_id": p_alice["id"], "appointment_id": appt_a["id"], "journey_id": j_id},
    ).json()
    visit_b = client.post(
        "/api/v1/visits/check-in",
        headers=rec_h,
        json={"patient_id": p_bob["id"], "doctor_id": doc["id"]},
    ).json()

    # Patient CANNOT create queue entries or call next (403)
    assert (
        client.post(
            "/api/v1/queue/entries",
            headers=alice_h,
            json={"visit_id": visit_a["id"], "department_id": dept["id"]},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/queue/department/{dept['id']}/call-next",
            headers=alice_h,
        ).status_code
        == 403
    )

    q_a = client.post(
        "/api/v1/queue/entries",
        headers=rec_h,
        json={"visit_id": visit_a["id"], "department_id": dept["id"]},
    ).json()
    q_b = client.post(
        "/api/v1/queue/entries",
        headers=rec_h,
        json={"visit_id": visit_b["id"], "department_id": dept["id"]},
    ).json()
    assert q_a["ticket_code"] == "CARDIO-001"
    assert q_b["ticket_code"] == "CARDIO-002"

    # Simulated wait-time estimates: Bob has Alice (1 patient) ahead -> >= 12 min
    pos_b = client.get(f"/api/v1/queue/position/{visit_b['id']}", headers=bob_h).json()
    assert pos_b["position_ahead"] == 1
    assert pos_b["wait_time_is_synthetic_estimate"] is True
    assert "Simulated" in pos_b["wait_time_disclaimer"]
    assert pos_b["estimated_wait_minutes"] == 12

    # Assistant reports exact backend simulated wait-time estimate (never hallucinated)
    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=bob_h,
        json={},
    ).json()["id"]
    q_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=bob_h,
        json={"content": "How do I check my queue position?"},
    ).json()["assistant_message"]
    assert "CARDIO-002" in q_turn["content"]
    assert "12 minutes" in q_turn["content"]
    assert "Simulated queue wait estimate" in q_turn["content"]

    # Staff calls next waiting -> advances CARDIO-001 to CALLED & emits queue_update
    called = client.post(
        f"/api/v1/queue/department/{dept['id']}/call-next", headers=rec_h
    )
    assert called.status_code == 200
    assert called.json()["ticket_code"] == "CARDIO-001"
    assert called.json()["status"] == "called"

    # Invalid backward queue transition after COMPLETED is blocked
    client.patch(
        f"/api/v1/queue/entries/{q_a['id']}/status",
        headers=rec_h,
        json={"status": "serving"},
    )
    client.patch(
        f"/api/v1/queue/entries/{q_a['id']}/status",
        headers=rec_h,
        json={"status": "completed"},
    )
    invalid_q = client.patch(
        f"/api/v1/queue/entries/{q_a['id']}/status",
        headers=rec_h,
        json={"status": "waiting"},
    )
    assert invalid_q.status_code == 422

    # 4. Discharge workflow + RBAC (receptionist cannot draft/approve) + Assistant explanation
    assert (
        client.post(
            "/api/v1/discharge",
            headers=rec_h,
            json={"visit_id": visit_a["id"], "approved_instructions": "Take 20 mg once daily."},
        ).status_code
        == 403
    )
    dis = client.post(
        "/api/v1/discharge",
        headers=doc_h,
        json={
            "visit_id": visit_a["id"],
            "approved_instructions": "Take 20 mg once daily after breakfast. Avoid heavy lifting.",
        },
    ).json()

    # Patient cannot approve their own discharge
    assert (
        client.post(
            f"/api/v1/discharge/{dis['id']}/approve",
            headers=alice_h,
            json={"approval_status": "approved"},
        ).status_code
        == 403
    )
    approved = client.post(
        f"/api/v1/discharge/{dis['id']}/approve",
        headers=doc_h,
        json={"approval_status": "approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "approved"

    # Alice asks Assistant to explain her approved discharge instructions (meaning preserved)
    conv_a = client.post(
        "/api/v1/assistant/conversations",
        headers=alice_h,
        json={"journey_id": j_id},
    ).json()["id"]
    dis_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_a}/messages",
        headers=alice_h,
        json={"content": "Explain my discharge instructions"},
    ).json()["assistant_message"]
    assert "clinically_approved=True" in dis_turn["content"]
    assert "Take 20 mg once daily after breakfast. Avoid heavy lifting." in dis_turn["content"]
    assert "Guidance on your approved instructions" in dis_turn["content"]

    # 5. Follow-up scheduling + Assistant Q&A + All 6 notifications + Simulated dispatch & read RBAC
    fu_day = (date.today() + timedelta(days=14)).isoformat()
    fu = client.post(
        "/api/v1/follow-ups",
        headers=doc_h,
        json={
            "patient_id": p_alice["id"],
            "visit_id": visit_a["id"],
            "scheduled_date": fu_day,
            "notes": "Bring ECG report",
        },
    )
    assert fu.status_code == 201

    fu_turn = client.post(
        f"/api/v1/assistant/conversations/{conv_a}/messages",
        headers=alice_h,
        json={"content": "When is my follow-up?"},
    ).json()["assistant_message"]
    assert fu_day in fu_turn["content"]
    assert "Bring ECG report" in fu_turn["content"]

    all_alice_notifs = client.get("/api/v1/notifications", headers=alice_h).json()
    all_types = {n["notification_type"] for n in all_alice_notifs}
    assert {
        "appointment_confirmation",
        "appointment_reminder",
        "registration_update",
        "queue_update",
        "discharge_summary",
        "follow_up_reminder",
    }.issubset(all_types)

    # Confirm patient cannot dispatch notifications or mark another patient's notification read
    assert client.post("/api/v1/notifications/dispatch-due", headers=alice_h).status_code == 403
    sample_notif_id = all_alice_notifs[0]["id"]
    assert (
        client.patch(f"/api/v1/notifications/{sample_notif_id}/read", headers=bob_h).status_code
        == 403
    )

    # Simulated scheduled dispatch delivers due notifications and (with demo flag) future ones
    pending_before = [
        n for n in all_alice_notifs if n["delivery_status"] == DeliveryStatus.PENDING.value
    ]
    assert len(pending_before) >= 2

    # Make one pending reminder due and test natural scheduled due-time dispatch first
    due_notif = db_session.get(Notification, UUID(pending_before[0]["id"]))
    assert due_notif is not None
    due_notif.scheduled_at = due_notif.scheduled_at - timedelta(days=30)
    db_session.commit()

    due_dispatched = NotificationService.dispatch_due_notifications(db_session)
    assert any(n.id == due_notif.id for n in due_dispatched)

    # Staff dispatches remaining future scheduled reminders in simulated demo mode
    demo_dispatch = client.post(
        "/api/v1/notifications/dispatch-due?include_future_for_demo=true",
        headers=rec_h,
    )
    assert demo_dispatch.status_code == 200
    assert demo_dispatch.json()["dispatched_count"] >= 1

    # Alice marks her in-app notification as read
    read_resp = client.patch(
        f"/api/v1/notifications/{sample_notif_id}/read", headers=alice_h
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
