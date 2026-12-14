from datetime import date, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidStateTransitionError
from app.core.security import hash_password
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyStage, JourneyStatus
from app.modules.journeys.state_machine import (
    validate_interrupt,
    validate_resume,
    validate_stage_transition,
)


def test_valid_and_invalid_stage_transitions() -> None:
    # Valid happy path
    validate_stage_transition(
        current_stage=JourneyStage.ENQUIRY,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.APPOINTMENT,
    )
    validate_stage_transition(
        current_stage=JourneyStage.APPOINTMENT,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.REGISTRATION,
    )
    validate_stage_transition(
        current_stage=JourneyStage.REGISTRATION,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.VISIT,
    )
    validate_stage_transition(
        current_stage=JourneyStage.VISIT,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.DISCHARGE,
    )
    validate_stage_transition(
        current_stage=JourneyStage.DISCHARGE,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.FOLLOW_UP,
    )
    validate_stage_transition(
        current_stage=JourneyStage.FOLLOW_UP,
        current_status=JourneyStatus.ACTIVE,
        target_stage=JourneyStage.COMPLETED,
    )

    # Invalid jumps raise InvalidStateTransitionError
    for src, dst in [
        (JourneyStage.ENQUIRY, JourneyStage.VISIT),
        (JourneyStage.ENQUIRY, JourneyStage.DISCHARGE),
        (JourneyStage.ENQUIRY, JourneyStage.COMPLETED),
        (JourneyStage.APPOINTMENT, JourneyStage.DISCHARGE),
        (JourneyStage.REGISTRATION, JourneyStage.DISCHARGE),
        (JourneyStage.VISIT, JourneyStage.FOLLOW_UP),
        (JourneyStage.VISIT, JourneyStage.COMPLETED),
        (JourneyStage.COMPLETED, JourneyStage.ENQUIRY),
    ]:
        with pytest.raises(InvalidStateTransitionError):
            validate_stage_transition(
                current_stage=src,
                current_status=JourneyStatus.ACTIVE,
                target_stage=dst,
            )


def test_interrupted_and_terminal_status_guards() -> None:
    with pytest.raises(InvalidStateTransitionError):
        validate_stage_transition(
            current_stage=JourneyStage.APPOINTMENT,
            current_status=JourneyStatus.INTERRUPTED,
            target_stage=JourneyStage.REGISTRATION,
        )

    with pytest.raises(InvalidStateTransitionError):
        validate_stage_transition(
            current_stage=JourneyStage.COMPLETED,
            current_status=JourneyStatus.COMPLETED,
            target_stage=JourneyStage.ENQUIRY,
        )

    validate_interrupt(JourneyStatus.ACTIVE)
    with pytest.raises(InvalidStateTransitionError):
        validate_interrupt(JourneyStatus.INTERRUPTED)
    with pytest.raises(InvalidStateTransitionError):
        validate_interrupt(JourneyStatus.COMPLETED)

    validate_resume(JourneyStatus.INTERRUPTED)
    validate_resume(JourneyStatus.ON_HOLD)
    with pytest.raises(InvalidStateTransitionError):
        validate_resume(JourneyStatus.ACTIVE)


def test_journey_policy_guards_interrupt_resume_and_staff_override(
    client: TestClient, db_session: Session
) -> None:
    admin = User(
        email="admin.sm@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin SM",
        role=UserRole.ADMIN,
    )
    nurse = User(
        email="nurse.sm@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Nurse SM",
        role=UserRole.NURSE,
    )
    db_session.add_all([admin, nurse])
    db_session.commit()

    admin_token = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.sm@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    nurse_token = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "nurse.sm@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_token}"}
    nurse_h = {"Authorization": f"Bearer {nurse_token}"}

    # Setup department, doctor, availability
    dept = client.post(
        "/api/v1/departments",
        headers=admin_h,
        json={"code": "GEN", "name": "General Medicine"},
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-SM1",
            "department_id": dept["id"],
            "full_name": "Dr. State Machine",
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
            "start_time": time(10, 0).isoformat(),
            "end_time": time(12, 0).isoformat(),
            "slot_duration_minutes": 30,
        },
    )

    # Register patient & create profile
    p_token = client.post(
        "/api/v1/auth/register",
        json={
            "email": "patient.sm@example.com",
            "password": "Password123!",
            "full_name": "Sam Patient",
        },
    ).json()["access_token"]
    p_h = {"Authorization": f"Bearer {p_token}"}
    patient = client.post(
        "/api/v1/patients",
        headers=p_h,
        json={"first_name": "Sam", "last_name": "Patient"},
    ).json()

    # Create journey -> starts at ENQUIRY
    journey = client.post("/api/v1/journeys", headers=p_h, json={}).json()
    j_id = journey["id"]
    assert journey["current_stage"] == "ENQUIRY"

    # Cannot complete journey prematurely from ENQUIRY (409)
    assert client.post(f"/api/v1/journeys/{j_id}/complete", headers=p_h).status_code == 409

    # Interrupt journey -> stage preserved, booking blocked while interrupted (409)
    interrupted = client.post(
        f"/api/v1/journeys/{j_id}/interrupt",
        headers=p_h,
        json={"reason": "Patient needs to confirm travel dates"},
    )
    assert interrupted.status_code == 200
    assert interrupted.json()["status"] == "interrupted"

    slots = client.get(
        f"/api/v1/appointments/slots?target_date={target_day.isoformat()}&doctor_id={doc['id']}",
        headers=p_h,
    ).json()
    assert (
        client.post(
            "/api/v1/appointments",
            headers=p_h,
            json={
                "doctor_id": doc["id"],
                "journey_id": j_id,
                "scheduled_at": slots[0]["scheduled_at"],
            },
        ).status_code
        == 409
    )

    # Resume journey -> booking now succeeds and advances stage to APPOINTMENT
    resumed = client.post(f"/api/v1/journeys/{j_id}/resume", headers=p_h)
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "active"

    appt = client.post(
        "/api/v1/appointments",
        headers=p_h,
        json={"doctor_id": doc["id"], "journey_id": j_id, "scheduled_at": slots[0]["scheduled_at"]},
    )
    assert appt.status_code == 201
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"]
        == "APPOINTMENT"
    )

    # Policy guard: submitting registration (pending) does NOT advance stage to REGISTRATION
    reg = client.post(
        "/api/v1/registrations",
        headers=p_h,
        json={"journey_id": j_id, "submitted_info": {"consent_accepted": True}},
    ).json()
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"]
        == "APPOINTMENT"
    )

    # Policy guard: check-in without verified registration fails (422)
    assert (
        client.post(
            "/api/v1/visits/check-in",
            headers=p_h,
            json={"appointment_id": appt.json()["id"], "journey_id": j_id},
        ).status_code
        == 422
    )

    # Staff verifies registration -> advances to REGISTRATION
    assert (
        client.post(
            f"/api/v1/registrations/{reg['id']}/verify",
            headers=admin_h,
            json={"verification_status": "verified"},
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"]
        == "REGISTRATION"
    )

    # Check-in -> advances to VISIT
    visit = client.post(
        "/api/v1/visits/check-in",
        headers=p_h,
        json={"appointment_id": appt.json()["id"], "journey_id": j_id},
    )
    assert visit.status_code == 201
    v_id = visit.json()["id"]
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"] == "VISIT"
    )

    # Policy guard: draft discharge does NOT advance stage to DISCHARGE
    dis = client.post(
        "/api/v1/discharge",
        headers=nurse_h,
        json={"visit_id": v_id, "approved_instructions": "Drink water and rest."},
    ).json()
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"] == "VISIT"
    )

    # Admin/Doctor approves discharge -> advances to DISCHARGE
    assert (
        client.post(
            f"/api/v1/discharge/{dis['id']}/approve",
            headers=admin_h,
            json={"approval_status": "approved"},
        ).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"] == "DISCHARGE"
    )

    # Schedule follow-up -> advances to FOLLOW_UP; cannot complete while follow-up is scheduled
    fu = client.post(
        "/api/v1/follow-ups",
        headers=admin_h,
        json={
            "patient_id": patient["id"],
            "visit_id": v_id,
            "scheduled_date": (date.today() + timedelta(days=7)).isoformat(),
        },
    ).json()
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=p_h).json()["current_stage"] == "FOLLOW_UP"
    )
    assert client.post(f"/api/v1/journeys/{j_id}/complete", headers=p_h).status_code == 422

    # Finish follow-up -> completing journey now succeeds
    client.patch(
        f"/api/v1/follow-ups/{fu['id']}/status",
        headers=p_h,
        json={"status": "completed"},
    )
    completed = client.post(f"/api/v1/journeys/{j_id}/complete", headers=p_h)
    assert completed.status_code == 200
    assert completed.json()["current_stage"] == "COMPLETED"
    assert completed.json()["status"] == "completed"

    # Patient & Nurse cannot override; Admin can override with mandatory reason
    assert (
        client.post(
            f"/api/v1/journeys/{j_id}/override",
            headers=p_h,
            json={"target_stage": "FOLLOW_UP", "reason": "Unauthorized override attempt"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/journeys/{j_id}/override",
            headers=nurse_h,
            json={"target_stage": "FOLLOW_UP", "reason": "Nurse override attempt"},
        ).status_code
        == 403
    )
    overridden = client.post(
        f"/api/v1/journeys/{j_id}/override",
        headers=admin_h,
        json={
            "target_stage": "FOLLOW_UP",
            "reason": "Reopened by medical director for extra follow-up check.",
        },
    )
    assert overridden.status_code == 200
    assert overridden.json()["current_stage"] == "FOLLOW_UP"
    assert overridden.json()["status"] == "active"

    # Audit events table records full trail including override
    events = client.get(f"/api/v1/journeys/{j_id}/events", headers=p_h).json()
    event_types = [e["event_type"] for e in events]
    assert "journey_created" in event_types
    assert "journey_interrupted" in event_types
    assert "journey_resumed" in event_types
    assert "registration_submitted" in event_types
    assert "registration_verified" in event_types
    assert "discharge_drafted" in event_types
    assert "discharge_approved" in event_types
    assert "journey_completed" in event_types
    assert event_types[-1] == "staff_override"
