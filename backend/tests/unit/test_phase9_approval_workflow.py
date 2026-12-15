from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.approval import ApprovalManager
from app.core.exceptions import ForbiddenError, ValidationDomainError
from app.core.security import hash_password
from app.db.base import utc_now
from app.modules.ai_assistant.models import (
    AIActionProposal,
    AIConversation,
    AIMessage,
    MessageSender,
    ProposalActionType,
    ProposalStatus,
)
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.mock import MockLLMProvider
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.auth.models import User, UserRole
from app.modules.journeys.models import JourneyEvent
from app.modules.registrations.models import Registration


def _ist_hhmm(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(ZoneInfo("Asia/Kolkata")).strftime("%H:%M")


def _setup_patient_and_doctor(client: TestClient, db_session: Session):
    admin = User(
        email="admin.p5@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin P5",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.p5@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    dept = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "CARD", "name": "Cardiology"}
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-P5",
            "department_id": dept["id"],
            "full_name": "Dr. Sharma",
            "specialisation": "Cardiology",
        },
    ).json()
    friday = date(2026, 12, 18)
    client.post(
        f"/api/v1/doctors/{doc['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc["id"],
            "day_of_week": friday.weekday(),
            "start_time": time(10, 0).isoformat(),
            "end_time": time(13, 0).isoformat(),
            "slot_duration_minutes": 60,
        },
    )

    tok_a = client.post(
        "/api/v1/auth/register",
        json={"email": "alice.p5@example.com", "password": "Password123!", "full_name": "Alice P5"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/v1/auth/register",
        json={"email": "bob.p5@example.com", "password": "Password123!", "full_name": "Bob P5"},
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {tok_a}"}
    bob_h = {"Authorization": f"Bearer {tok_b}"}

    patient_a = client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={"first_name": "Alice", "last_name": "P5", "preferred_language": "en"},
    ).json()
    client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "P5", "preferred_language": "en"},
    )
    journey = client.post("/api/v1/journeys", headers=alice_h, json={}).json()
    return {
        "admin": admin,
        "admin_h": admin_h,
        "doc": doc,
        "patient_a": patient_a,
        "alice_h": alice_h,
        "bob_h": bob_h,
        "journey_id": journey["id"],
    }


def test_conversational_reschedule_cancel_and_low_confidence_speech_guard(
    client: TestClient, db_session: Session
) -> None:
    env = _setup_patient_and_doctor(client, db_session)
    provider = MockLLMProvider()
    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=env["alice_h"],
        json={"journey_id": env["journey_id"]},
    ).json()["id"]

    # Book initial slot via chat -> confirm via chat
    turn1 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Book Dr. Sharma on 2026-12-18 at 10 AM."},
    )
    assert turn1.status_code == 201
    proposal_id = turn1.json()["assistant_message"]["action_proposal"]["id"]

    # Scenario H: Low speech confidence on "Yes, book it." MUST NOT confirm booking.
    conv_obj = db_session.get(AIConversation, UUID(conv_id))
    alice_user = db_session.get(User, conv_obj.user_id)
    assert alice_user is not None
    _c, _u, low_conf_msg = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=UUID(conv_id),
        actor=alice_user,
        content="Yes, book it.",
        llm_provider=provider,
        speech_confidence=0.32,
    )
    assert "yes, book it" in low_conf_msg.content.lower()
    assert db_session.get(AIActionProposal, UUID(proposal_id)).status == ProposalStatus.PENDING

    # Clean confirmation executes initial 10:00 booking
    client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Yes, book it."},
    )
    appts = client.get("/api/v1/appointments", headers=env["alice_h"]).json()
    assert len(appts) == 1
    assert _ist_hhmm(appts[0]["scheduled_at"]) == "10:00"  # hospital local time

    # Conversational reschedule stages proposal without immediately modifying DB
    resched_stage = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Reschedule my appointment to 2026-12-18 at 11 AM."},
    )
    assert resched_stage.status_code == 201
    resched_prop = resched_stage.json()["assistant_message"]["action_proposal"]
    assert resched_prop is not None
    assert resched_prop["action_type"] == "RESCHEDULE_APPOINTMENT"
    assert client.get("/api/v1/appointments", headers=env["alice_h"]).json()[0]["status"] == (
        "confirmed"
    )

    # Confirm reschedule via natural language -> moves appointment to 11:00
    resched_done = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Yes, reschedule"},
    )
    assert resched_done.status_code == 201
    assert "rescheduled" in resched_done.json()["assistant_message"]["content"].lower()
    active_after = [
        a
        for a in client.get("/api/v1/appointments", headers=env["alice_h"]).json()
        if a["status"] == "confirmed"
    ]
    assert len(active_after) == 1
    assert _ist_hhmm(active_after[0]["scheduled_at"]) == "11:00"

    # Conversational cancel -> decline keeps appointment active -> re-request + confirm cancels
    cancel_stage = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Cancel my appointment"},
    )
    assert cancel_stage.json()["assistant_message"]["action_proposal"]["action_type"] == (
        "CANCEL_APPOINTMENT"
    )
    client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "No, cancel"},
    )
    still_confirmed = db_session.scalars(
        select(Appointment).where(Appointment.status == AppointmentStatus.CONFIRMED)
    ).all()
    assert len(still_confirmed) == 1

    cancel_stage2 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=env["alice_h"],
        json={"content": "Cancel my appointment"},
    )
    cancel_prop_id = cancel_stage2.json()["assistant_message"]["action_proposal"]["id"]
    confirm_cancel = client.post(
        f"/api/v1/assistant/proposals/{cancel_prop_id}/confirm", headers=env["alice_h"]
    )
    assert confirm_cancel.status_code == 200
    assert confirm_cancel.json()["status"] == "executed"
    assert (
        db_session.scalars(
            select(Appointment).where(Appointment.status == AppointmentStatus.CONFIRMED)
        ).all()
        == []
    )


def test_approval_manager_registration_profile_expiry_and_audit_trail(
    client: TestClient, db_session: Session
) -> None:
    env = _setup_patient_and_doctor(client, db_session)
    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=env["alice_h"],
        json={"journey_id": env["journey_id"]},
    ).json()["id"]
    conv_uuid = UUID(conv_id)
    conv = db_session.get(AIConversation, conv_uuid)
    alice_user = db_session.get(User, conv.user_id)
    bob_user = db_session.scalar(select(User).where(User.email == "bob.p5@example.com"))
    assert alice_user is not None and bob_user is not None

    def _stage(action_type: ProposalActionType, payload: dict, expired: bool = False) -> UUID:
        msg = AIMessage(
            conversation_id=conv_uuid,
            sender=MessageSender.ASSISTANT,
            content=f"Confirm {action_type.value}",
        )
        db_session.add(msg)
        db_session.flush()
        validated = ApprovalManager.validate_payload_for_action(action_type, payload)
        prop = AIActionProposal(
            conversation_id=conv_uuid,
            message_id=msg.id,
            user_id=alice_user.id,
            journey_id=UUID(env["journey_id"]),
            action_type=action_type,
            summary=f"Execute {action_type.value}",
            payload_json=validated,
            status=ProposalStatus.PENDING,
            expires_at=(
                utc_now() - timedelta(minutes=1) if expired else utc_now() + timedelta(minutes=15)
            ),
        )
        db_session.add(prop)
        db_session.commit()
        return prop.id

    # 1. Expired proposal must fail cleanly and mark EXPIRED.
    expired_id = _stage(
        ProposalActionType.UPDATE_PATIENT_PROFILE,
        {"phone": "+91-9111111111"},
        expired=True,
    )
    with pytest.raises(ValidationDomainError):
        ApprovalManager.execute_proposal(db_session, proposal_id=expired_id, actor=alice_user)
    assert db_session.get(AIActionProposal, expired_id).status == ProposalStatus.EXPIRED

    # 2. Cross-user approval attempt raises ForbiddenError.
    reg_prop_id = _stage(
        ProposalActionType.SUBMIT_REGISTRATION,
        {"journey_id": env["journey_id"], "submitted_info": {"gov_id": "PASS-123"}},
    )
    with pytest.raises(ForbiddenError):
        ApprovalManager.execute_proposal(db_session, proposal_id=reg_prop_id, actor=bob_user)

    # 3. Valid patient confirmation executes SUBMIT_REGISTRATION and records journey audit.
    reg_done = ApprovalManager.execute_proposal(
        db_session, proposal_id=reg_prop_id, actor=alice_user
    )
    assert reg_done.status == ProposalStatus.EXECUTED
    assert len(db_session.scalars(select(Registration)).all()) == 1

    # 4. UPDATE_PATIENT_PROFILE updates patient record & records audit trail.
    prof_prop_id = _stage(
        ProposalActionType.UPDATE_PATIENT_PROFILE,
        {"preferred_language": "hi", "phone": "+91-9888877777"},
    )
    prof_done = ApprovalManager.execute_proposal(
        db_session, proposal_id=prof_prop_id, actor=alice_user
    )
    assert prof_done.status == ProposalStatus.EXECUTED
    updated_me = client.get("/api/v1/patients/me", headers=env["alice_h"]).json()
    assert updated_me["preferred_language"] == "hi"
    assert updated_me["phone"] == "+91-9888877777"

    audit_events = db_session.scalars(
        select(JourneyEvent).where(JourneyEvent.journey_id == UUID(env["journey_id"]))
    ).all()
    assert any(ev.event_type == "agent_approval_executed" for ev in audit_events)
