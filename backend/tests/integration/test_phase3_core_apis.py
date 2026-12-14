from datetime import date, datetime, time, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.auth.models import User, UserRole


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_staff(
    db_session: Session, *, email: str, full_name: str, role: UserRole
) -> User:
    user = User(
        email=email,
        password_hash=hash_password("StaffPass123!"),
        full_name=full_name,
        role=role,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _login(client: TestClient, email: str, password: str, *, staff: bool = False) -> str:
    endpoint = "/api/v1/auth/staff/login" if staff else "/api/v1/auth/login"
    resp = client.post(endpoint, json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_end_to_end_core_apis_rbac_and_concurrency(
    client: TestClient, db_session: Session
) -> None:
    # Unauthenticated requests to protected endpoints fail with 401
    assert client.get("/api/v1/patients/me").status_code == 401
    assert client.get("/api/v1/departments").status_code == 401

    # Seed staff accounts
    _create_staff(
        db_session, email="admin@hospital.example.com", full_name="Admin User", role=UserRole.ADMIN
    )
    _create_staff(
        db_session,
        email="reception@hospital.example.com",
        full_name="Sam Reception",
        role=UserRole.RECEPTIONIST,
    )
    _create_staff(
        db_session, email="nurse@hospital.example.com", full_name="Nina Nurse", role=UserRole.NURSE
    )
    _create_staff(
        db_session,
        email="doctor@hospital.example.com",
        full_name="Dr. Elena Vance",
        role=UserRole.DOCTOR,
    )

    admin_h = _auth(_login(client, "admin@hospital.example.com", "StaffPass123!", staff=True))
    rec_h = _auth(_login(client, "reception@hospital.example.com", "StaffPass123!", staff=True))
    nurse_h = _auth(_login(client, "nurse@hospital.example.com", "StaffPass123!", staff=True))
    doc_h = _auth(_login(client, "doctor@hospital.example.com", "StaffPass123!", staff=True))

    # Patient registration & login
    reg_a = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "password": "Password123!",
            "full_name": "Alice Patient",
        },
    )
    assert reg_a.status_code == 201
    token_a = _login(client, "alice@example.com", "Password123!")
    alice_h = _auth(token_a)
    assert client.get("/api/v1/auth/me", headers=alice_h).json()["role"] == "patient"

    # Patient cannot use staff login endpoint
    assert (
        client.post(
            "/api/v1/auth/staff/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        ).status_code
        == 403
    )

    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "password": "Password123!",
            "full_name": "Bob Patient",
        },
    )
    assert reg_b.status_code == 201
    bob_h = _auth(reg_b.json()["access_token"])

    # Create & update patient profiles
    p_alice = client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={
            "first_name": "Alice",
            "last_name": "Patient",
            "date_of_birth": "1992-05-10",
            "phone": "+1-555-0101",
            "preferred_language": "en",
            "address": "123 Synthetic Ave",
        },
    )
    assert p_alice.status_code == 201
    alice_id = p_alice.json()["id"]

    p_bob = client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "Patient", "preferred_language": "es"},
    )
    assert p_bob.status_code == 201

    assert (
        client.patch(
            "/api/v1/patients/me",
            headers=alice_h,
            json={"preferred_language": "hi"},
        ).json()["preferred_language"]
        == "hi"
    )

    # Anti-ID-spoofing & RBAC: Bob cannot view/edit Alice or search patients
    assert client.get(f"/api/v1/patients/{alice_id}", headers=bob_h).status_code == 403
    assert (
        client.patch(
            f"/api/v1/patients/{alice_id}", headers=bob_h, json={"first_name": "Hacked"}
        ).status_code
        == 403
    )
    assert client.get("/api/v1/patients/search?q=Alice", headers=bob_h).status_code == 403
    assert len(client.get("/api/v1/patients/search?q=Alice", headers=rec_h).json()) == 1

    # Departments & Doctors
    assert (
        client.post(
            "/api/v1/departments",
            headers=alice_h,
            json={"code": "CARDIO", "name": "Cardiology"},
        ).status_code
        == 403
    )
    dept_cardio = client.post(
        "/api/v1/departments",
        headers=admin_h,
        json={"code": "CARDIO", "name": "Cardiology", "floor_location": "Floor 2"},
    ).json()
    dept_derm = client.post(
        "/api/v1/departments",
        headers=admin_h,
        json={"code": "DERM", "name": "Dermatology", "floor_location": "Floor 3"},
    ).json()

    assert len(client.get("/api/v1/departments", headers=alice_h).json()) == 2

    doc1 = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-101",
            "department_id": dept_cardio["id"],
            "full_name": "Dr. Elena Vance",
            "specialisation": "Cardiology",
        },
    ).json()
    client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-202",
            "department_id": dept_derm["id"],
            "full_name": "Dr. Raj Patel",
            "specialisation": "Dermatology",
        },
    )

    filtered_docs = client.get(
        f"/api/v1/doctors?department_id={dept_cardio['id']}", headers=alice_h
    ).json()
    assert len(filtered_docs) == 1
    assert filtered_docs[0]["id"] == doc1["id"]

    target_day = date.today() + timedelta(days=2)
    avail = client.post(
        f"/api/v1/doctors/{doc1['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc1["id"],
            "day_of_week": target_day.weekday(),
            "start_time": time(9, 0).isoformat(),
            "end_time": time(11, 0).isoformat(),
            "slot_duration_minutes": 30,
        },
    )
    assert avail.status_code == 201
    assert (
        len(client.get(f"/api/v1/doctors/{doc1['id']}/availability", headers=alice_h).json()) == 1
    )

    # Journeys
    journey = client.post(
        "/api/v1/journeys", headers=alice_h, json={"preferred_language": "hi"}
    ).json()
    assert journey["current_stage"] == "ENQUIRY"
    assert (
        client.get("/api/v1/journeys/current", headers=alice_h).json()["id"] == journey["id"]
    )
    # Bob cannot spoof Alice's patient_id when creating a journey
    assert (
        client.post(
            "/api/v1/journeys", headers=bob_h, json={"patient_id": alice_id}
        ).status_code
        == 403
    )

    # Appointment slots, booking, double-booking prevention, reschedule, cancel
    slots = client.get(
        f"/api/v1/appointments/slots?target_date={target_day.isoformat()}&doctor_id={doc1['id']}",
        headers=alice_h,
    ).json()
    assert len(slots) == 4
    slot_0 = slots[0]["scheduled_at"]
    slot_1 = slots[1]["scheduled_at"]

    # Bob cannot spoof Alice's patient_id when booking
    assert (
        client.post(
            "/api/v1/appointments",
            headers=bob_h,
            json={"patient_id": alice_id, "doctor_id": doc1["id"], "scheduled_at": slot_0},
        ).status_code
        == 403
    )

    appt_a = client.post(
        "/api/v1/appointments",
        headers=alice_h,
        json={
            "doctor_id": doc1["id"],
            "journey_id": journey["id"],
            "scheduled_at": slot_0,
            "reason_for_visit": "Routine cardiology review",
        },
    )
    assert appt_a.status_code == 201
    appt_a_id = appt_a.json()["id"]

    # Double-booking slot_0 fails with 409 Conflict
    assert (
        client.post(
            "/api/v1/appointments",
            headers=bob_h,
            json={"doctor_id": doc1["id"], "scheduled_at": slot_0},
        ).status_code
        == 409
    )

    # Alice reschedules to slot_1 -> frees slot_0 atomically
    resched = client.post(
        f"/api/v1/appointments/{appt_a_id}/reschedule",
        headers=alice_h,
        json={"new_scheduled_at": slot_1},
    )
    assert resched.status_code == 200
    new_appt_a_id = resched.json()["id"]

    # Bob can now book slot_0, then cancel it
    appt_b = client.post(
        "/api/v1/appointments",
        headers=bob_h,
        json={"doctor_id": doc1["id"], "scheduled_at": slot_0},
    )
    assert appt_b.status_code == 201
    assert (
        client.post(
            f"/api/v1/appointments/{appt_b.json()['id']}/cancel", headers=bob_h
        ).status_code
        == 200
    )

    # Registrations
    reg = client.post(
        "/api/v1/registrations",
        headers=alice_h,
        json={
            "journey_id": journey["id"],
            "submitted_info": {"consent_accepted": True, "emergency_contact": "Ravi"},
        },
    )
    assert reg.status_code == 201
    reg_id = reg.json()["id"]
    assert client.get(f"/api/v1/registrations/{reg_id}", headers=alice_h).status_code == 200
    assert (
        client.post(
            f"/api/v1/registrations/{reg_id}/verify",
            headers=alice_h,
            json={"verification_status": "verified"},
        ).status_code
        == 403
    )
    verified = client.post(
        f"/api/v1/registrations/{reg_id}/verify",
        headers=rec_h,
        json={"verification_status": "verified"},
    )
    assert verified.status_code == 200
    assert verified.json()["verification_status"] == "verified"

    # Visit Check-In & Queue Management
    visit = client.post(
        "/api/v1/visits/check-in",
        headers=rec_h,
        json={
            "patient_id": alice_id,
            "appointment_id": new_appt_a_id,
            "journey_id": journey["id"],
        },
    )
    assert visit.status_code == 201
    visit_id = visit.json()["id"]
    assert len(client.get("/api/v1/visits", headers=alice_h).json()) == 1

    queue_entry = client.post(
        "/api/v1/queue/entries",
        headers=rec_h,
        json={"visit_id": visit_id, "department_id": dept_cardio["id"]},
    )
    assert queue_entry.status_code == 201
    queue_id = queue_entry.json()["id"]
    assert queue_entry.json()["ticket_code"] == "CARDIO-001"

    pos = client.get(f"/api/v1/queue/position/{visit_id}", headers=alice_h)
    assert pos.status_code == 200
    assert pos.json()["position_ahead"] == 0

    # Department board hides Alice's visit_id from Bob
    board_for_bob = client.get(
        f"/api/v1/queue/department/{dept_cardio['id']}", headers=bob_h
    ).json()
    assert board_for_bob[0]["visit_id"] is None
    assert board_for_bob[0]["is_mine"] is False

    assert (
        client.patch(
            f"/api/v1/queue/entries/{queue_id}/status",
            headers=rec_h,
            json={"status": "serving"},
        ).json()["status"]
        == "serving"
    )
    assert (
        client.get(f"/api/v1/visits/{visit_id}", headers=alice_h).json()["status"]
        == "in_consultation"
    )
    assert (
        client.get(f"/api/v1/journeys/{journey['id']}", headers=alice_h).json()["current_stage"]
        == "VISIT"
    )

    # Discharge (nurse drafts, doctor approves; nurse/patient cannot approve)
    draft_dis = client.post(
        "/api/v1/discharge",
        headers=nurse_h,
        json={
            "visit_id": visit_id,
            "approved_instructions": "Rest, hydrate, and avoid strenuous activity.",
        },
    )
    assert draft_dis.status_code == 201
    discharge_id = draft_dis.json()["id"]

    assert (
        client.post(
            f"/api/v1/discharge/{discharge_id}/approve",
            headers=nurse_h,
            json={"approval_status": "approved"},
        ).status_code
        == 403
    )
    approved_dis = client.post(
        f"/api/v1/discharge/{discharge_id}/approve",
        headers=doc_h,
        json={"approval_status": "approved"},
    )
    assert approved_dis.status_code == 200
    assert approved_dis.json()["approval_status"] == "approved"
    assert (
        client.get(f"/api/v1/discharge/visit/{visit_id}", headers=alice_h).status_code == 200
    )
    assert client.get("/api/v1/discharge", headers=alice_h).status_code == 403
    assert len(client.get("/api/v1/discharge", headers=doc_h).json()) == 1

    # Follow-Up & Notifications
    fu_date = (date.today() + timedelta(days=14)).isoformat()
    follow_up = client.post(
        "/api/v1/follow-ups",
        headers=doc_h,
        json={
            "patient_id": alice_id,
            "visit_id": visit_id,
            "scheduled_date": fu_date,
            "notes": "Return in 14 days for follow-up.",
        },
    )
    assert follow_up.status_code == 201
    fu_id = follow_up.json()["id"]

    notifs = client.get("/api/v1/notifications", headers=alice_h).json()
    notif_types = {n["notification_type"] for n in notifs}
    assert "follow_up_reminder" in notif_types

    custom_notif = client.post(
        "/api/v1/notifications",
        headers=rec_h,
        json={
            "patient_id": alice_id,
            "notification_type": "general",
            "message": "Your lab slip is ready at reception.",
            "scheduled_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert custom_notif.status_code == 201
    assert (
        client.patch(
            f"/api/v1/notifications/{custom_notif.json()['id']}/status",
            headers=rec_h,
            json={"delivery_status": "delivered"},
        ).json()["delivery_status"]
        == "delivered"
    )
    assert (
        client.patch(
            f"/api/v1/follow-ups/{fu_id}/status",
            headers=alice_h,
            json={"status": "completed"},
        ).json()["status"]
        == "completed"
    )

    # Journey history contains persistent audit events chronologically
    history = client.get("/api/v1/journeys/history", headers=alice_h)
    assert history.status_code == 200
    event_types = {ev["event_type"] for ev in history.json()[0]["events"]}
    assert {
        "journey_created",
        "appointment_booked",
        "appointment_rescheduled",
        "registration_submitted",
        "registration_verified",
        "visit_checked_in",
        "queue_ticket_issued",
        "queue_serving",
        "discharge_drafted",
        "discharge_approved",
        "follow_up_scheduled",
        "follow_up_completed",
    }.issubset(event_types)
