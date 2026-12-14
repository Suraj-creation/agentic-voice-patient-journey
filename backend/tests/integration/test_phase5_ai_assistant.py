from datetime import date, time, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ExternalServiceError
from app.core.security import hash_password
from app.modules.ai_assistant.orchestrator import AssistantOrchestrator
from app.modules.ai_assistant.providers.base import LLMMessage, LLMProvider, LLMStructuredAnalysis
from app.modules.auth.models import User, UserRole


class _FailingLLMProvider(LLMProvider):
    """Simulates a Gemini API failure / timeout to test graceful degradation."""

    def analyze_turn(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        context_summary: dict,
    ) -> LLMStructuredAnalysis:
        raise ExternalServiceError("Simulated Gemini timeout")

    def generate_response(
        self,
        *,
        system_prompt: str,
        history: list[LLMMessage],
        user_message: str,
        language: str,
        context_summary: dict,
        tool_results: list[dict],
        draft_reply: str,
    ) -> str:
        raise ExternalServiceError("Simulated Gemini outage")


def test_ai_assistant_tools_confirmations_safety_and_permissions(
    client: TestClient, db_session: Session
) -> None:
    admin = User(
        email="admin.ai@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin AI",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_token = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.ai@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_token}"}

    # Seed department, doctor, availability
    dept = client.post(
        "/api/v1/departments",
        headers=admin_h,
        json={"code": "CARDIO", "name": "Cardiology"},
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-AI1",
            "department_id": dept["id"],
            "full_name": "Dr. Elena Vance",
            "specialisation": "Cardiology",
        },
    ).json()
    target_day = date.today() + timedelta(days=2)
    client.post(
        f"/api/v1/doctors/{doc['id']}/availability",
        headers=admin_h,
        json={
            "doctor_id": doc["id"],
            "day_of_week": target_day.weekday(),
            "start_time": time(9, 0).isoformat(),
            "end_time": time(10, 0).isoformat(),
            "slot_duration_minutes": 30,
        },
    )

    # Register two patients
    tok_a = client.post(
        "/api/v1/auth/register",
        json={"email": "alice.ai@example.com", "password": "Password123!", "full_name": "Alice AI"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/v1/auth/register",
        json={"email": "bob.ai@example.com", "password": "Password123!", "full_name": "Bob AI"},
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {tok_a}"}
    bob_h = {"Authorization": f"Bearer {tok_b}"}

    p_alice = client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={"first_name": "Alice", "last_name": "AI", "preferred_language": "en"},
    ).json()
    client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "AI", "preferred_language": "en"},
    )

    journey = client.post("/api/v1/journeys", headers=alice_h, json={}).json()
    j_id = journey["id"]

    # Staff cannot use patient assistant endpoints (403)
    assert (
        client.post("/api/v1/assistant/conversations", headers=admin_h, json={}).status_code
        == 403
    )

    # Alice starts conversation
    conv = client.post(
        "/api/v1/assistant/conversations",
        headers=alice_h,
        json={"journey_id": j_id, "language": "en"},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    # Bob cannot access or message Alice's conversation (403)
    assert (
        client.get(f"/api/v1/assistant/conversations/{conv_id}/messages", headers=bob_h).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/assistant/conversations/{conv_id}/messages",
            headers=bob_h,
            json={"content": "Show me Alice's appointments"},
        ).status_code
        == 403
    )

    # 1. Search doctors ("Show me cardiologists")
    t1 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "Show me cardiologists"},
    )
    assert t1.status_code == 201
    assert "Dr. Elena Vance" in t1.json()["assistant_message"]["content"]
    assert t1.json()["assistant_message"]["intent"] == "search_doctors"

    # 2. Registration documents FAQ
    t2 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "What documents are needed for registration?"},
    )
    assert t2.status_code == 201
    assert "photo ID" in t2.json()["assistant_message"]["content"]

    # 3. Unavailable date returns no invented slots & no proposal
    empty_day = target_day + timedelta(days=1)
    t_empty = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={
            "content": (
                f"I want to book an appointment with a cardiologist on {empty_day.isoformat()}"
            )
        },
    )
    assert t_empty.status_code == 201
    assert t_empty.json()["assistant_message"]["action_proposal"] is None
    assert "No appointment slots are available" in t_empty.json()["assistant_message"]["content"]

    # 4. Book appointment intent on available day creates pending proposal WITHOUT DB booking yet
    t3 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={
            "content": (
                f"I want to book an appointment with a cardiologist on {target_day.isoformat()}"
            )
        },
    )
    assert t3.status_code == 201
    proposal = t3.json()["assistant_message"]["action_proposal"]
    assert proposal is not None
    assert proposal["status"] == "pending"
    assert proposal["action_type"] == "BOOK_APPOINTMENT"
    assert len(client.get("/api/v1/appointments", headers=alice_h).json()) == 0
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=alice_h).json()["current_stage"]
        == "ENQUIRY"
    )

    # Bob cannot confirm Alice's proposal (403)
    bob_confirm = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/confirm", headers=bob_h
    )
    assert bob_confirm.status_code == 403

    # Alice confirms proposal -> creates Appointment & advances journey to APPOINTMENT
    confirmed = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/confirm", headers=alice_h
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "executed"
    appts = client.get("/api/v1/appointments", headers=alice_h).json()
    assert len(appts) == 1
    appt_id = appts[0]["id"]
    assert (
        client.get(f"/api/v1/journeys/{j_id}", headers=alice_h).json()["current_stage"]
        == "APPOINTMENT"
    )

    # Re-confirming fails with 409
    reconfirm = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/confirm", headers=alice_h
    )
    assert reconfirm.status_code == 409

    # 5. "When is my appointment?" uses real backend appointment
    t4 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "When is my appointment?"},
    )
    assert t4.status_code == 201
    assert "scheduled for" in t4.json()["assistant_message"]["content"]

    # 6. Medical safety escalation blocks diagnosis/prescription requests
    t_med = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "I have chest pain, can you diagnose me and prescribe medicine?"},
    )
    assert t_med.status_code == 201
    assert t_med.json()["assistant_message"]["safety_flagged"] is True
    assert t_med.json()["assistant_message"]["action_proposal"] is None

    # Complete registration, check-in, queue, discharge, follow-up, then query via AI
    reg = client.post(
        "/api/v1/registrations",
        headers=alice_h,
        json={"journey_id": j_id, "submitted_info": {"consent_accepted": True}},
    ).json()
    client.post(
        f"/api/v1/registrations/{reg['id']}/verify",
        headers=admin_h,
        json={"verification_status": "verified"},
    )
    visit = client.post(
        "/api/v1/visits/check-in",
        headers=admin_h,
        json={"patient_id": p_alice["id"], "appointment_id": appt_id, "journey_id": j_id},
    ).json()
    client.post(
        "/api/v1/queue/entries",
        headers=admin_h,
        json={"visit_id": visit["id"], "department_id": dept["id"]},
    )

    t_q = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "How do I check my queue position?"},
    )
    assert t_q.status_code == 201
    assert "CARDIO-001" in t_q.json()["assistant_message"]["content"]

    t_dis = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "What happens after discharge?"},
    )
    assert t_dis.status_code == 201
    assert "approved" in t_dis.json()["assistant_message"]["content"].lower()

    dis = client.post(
        "/api/v1/discharge",
        headers=admin_h,
        json={"visit_id": visit["id"], "approved_instructions": "Rest."},
    ).json()
    client.post(
        f"/api/v1/discharge/{dis['id']}/approve",
        headers=admin_h,
        json={"approval_status": "approved"},
    )
    fu_day = (date.today() + timedelta(days=10)).isoformat()
    client.post(
        "/api/v1/follow-ups",
        headers=admin_h,
        json={"patient_id": p_alice["id"], "visit_id": visit["id"], "scheduled_date": fu_day},
    )

    t_fu = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "When is my follow-up?"},
    )
    assert t_fu.status_code == 201
    assert fu_day in t_fu.json()["assistant_message"]["content"]

    # 7. Interrupt & resume conversation preserves persistent history
    inter = client.post(f"/api/v1/assistant/conversations/{conv_id}/interrupt", headers=alice_h)
    assert inter.status_code == 200
    assert inter.json()["status"] == "interrupted"

    resumed = client.post(
        "/api/v1/assistant/conversations",
        headers=alice_h,
        json={"journey_id": j_id, "language": "en"},
    )
    assert resumed.status_code == 201
    assert resumed.json()["id"] == conv_id
    assert resumed.json()["status"] == "active"

    # 8. Failing LLM provider degrades gracefully using deterministic fallback
    alice_user = db_session.get(User, UUID(resumed.json()["user_id"]))
    assert alice_user is not None
    _c, _u, degraded_reply = AssistantOrchestrator.send_message(
        db_session,
        conversation_id=UUID(resumed.json()["id"]),
        actor=alice_user,
        content="Show me cardiologists",
        llm_provider=_FailingLLMProvider(),
    )
    assert "Dr. Elena Vance" in degraded_reply.content
