from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.modules.auth.models import User, UserRole
from app.modules.observability.models import AgentTurnTrace

PW = "StaffPass123!"
SECRET_TEXT = "Which doctors are available in cardiology? zebra-marker-123"


def _staff_headers(client: TestClient, db: Session, email: str, role: UserRole) -> dict[str, str]:
    db.add(User(email=email, password_hash=hash_password(PW), full_name="Staff", role=role))
    db.commit()
    r = client.post("/api/v1/auth/staff/login", json={"email": email, "password": PW})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_turn_creates_one_trace_without_message_text(
    client: TestClient, db_session: Session
) -> None:
    tok = client.post(
        "/api/v1/auth/register",
        json={"email": "obs@example.com", "password": "Password123!", "full_name": "Obs Pat"},
    ).json()["access_token"]
    pat_h = {"Authorization": f"Bearer {tok}"}
    client.post(
        "/api/v1/patients",
        headers=pat_h,
        json={"first_name": "Obs", "last_name": "Pat", "preferred_language": "en"},
    )
    conv = client.post("/api/v1/assistant/conversations", headers=pat_h, json={}).json()
    r = client.post(
        f"/api/v1/assistant/conversations/{conv['id']}/messages",
        headers=pat_h,
        json={"content": SECRET_TEXT},
    )
    assert r.status_code == 201, r.text

    traces = db_session.scalars(select(AgentTurnTrace)).all()
    assert len(traces) == 1
    t = traces[0]
    assert t.intent and t.channel == "text" and t.latency_ms >= 0
    assert t.assistant_message_id is not None
    assert t.tool_count == len(t.tools_json)
    assert "zebra-marker-123" not in repr(t.tools_json) + str(t.intent)

    admin_h = _staff_headers(client, db_session, "obs.admin@example.com", UserRole.ADMIN)
    rows = client.get("/api/v1/admin/traces", headers=admin_h).json()
    assert len(rows) == 1 and rows[0]["patient_name"] == "Obs Pat"
    assert "zebra-marker-123" not in str(rows)
    assert client.get("/api/v1/admin/traces?outcome=nope", headers=admin_h).json() == []
    assert client.get("/api/v1/admin/traces?failed_only=true", headers=admin_h).json() == []
    s = client.get("/api/v1/admin/traces/summary", headers=admin_h).json()
    assert s["turns"] == 1 and s["voice_share"] == 0 and sum(s["by_outcome"].values()) == 1

    assert client.get("/api/v1/admin/traces", headers=pat_h).status_code == 403
    doc_h = _staff_headers(client, db_session, "obs.doc@example.com", UserRole.DOCTOR)
    assert client.get("/api/v1/admin/traces", headers=doc_h).status_code == 403
    assert client.get("/api/v1/admin/traces/summary", headers=doc_h).status_code == 403
