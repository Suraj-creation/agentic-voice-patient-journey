from datetime import date, time
from pathlib import Path
from uuid import UUID

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.agent.memory import SQLAlchemyCheckpointSaver
from app.agent.models import AgentCheckpoint, AgentExecutionState
from app.core.config import get_settings
from app.core.security import hash_password
from app.modules.auth.models import User, UserRole


def test_alembic_creates_and_drops_agent_persistence_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "phase4_alembic.db"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    try:
        alembic_cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        command.upgrade(alembic_cfg, "head")
        engine = create_engine(db_url)
        tables = set(inspect(engine).get_table_names())
        assert {"agent_checkpoints", "agent_execution_states"}.issubset(tables)

        command.downgrade(alembic_cfg, "d4f8a91b23c0")
        tables_after = set(inspect(engine).get_table_names())
        assert {"agent_checkpoints", "agent_execution_states"}.isdisjoint(tables_after)
        engine.dispose()
    finally:
        get_settings.cache_clear()


def test_sqlalchemy_checkpoint_saver_roundtrip_and_writes(tmp_path: Path) -> None:
    db_file = tmp_path / "checkpoint_roundtrip.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    from app.db.base import Base

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with SessionLocal() as db1:
        saver1 = SQLAlchemyCheckpointSaver(db1)
        cfg = {"configurable": {"thread_id": "conv-123", "checkpoint_ns": ""}}
        ck = {
            "v": 1,
            "id": "0001",
            "ts": "2026-12-14T17:00:00+00:00",
            "channel_values": {"step_count": 1, "current_intent": "book_appointment"},
            "channel_versions": {"step_count": "1"},
            "versions_seen": {},
        }
        saved_cfg = saver1.put(
            cfg,
            ck,  # type: ignore[arg-type]
            {"source": "loop", "step": 1},  # type: ignore[arg-type]
            {"step_count": "1"},
        )
        saver1.put_writes(saved_cfg, [("user_input", "Dr. Sharma")], task_id="task-1")
        db1.commit()

    # Read from a brand-new SQLAlchemy session to confirm DB durability.
    with SessionLocal() as db2:
        saver2 = SQLAlchemyCheckpointSaver(db2)
        loaded = saver2.get_tuple({"configurable": {"thread_id": "conv-123"}})
        assert loaded is not None
        assert loaded.checkpoint["id"] == "0001"
        assert loaded.checkpoint["channel_values"]["current_intent"] == "book_appointment"
        assert loaded.pending_writes == [("task-1", "user_input", "Dr. Sharma")]
        items = list(saver2.list({"configurable": {"thread_id": "conv-123"}}))
        assert len(items) == 1

        saver2.delete_thread("conv-123")
        db2.commit()
        assert saver2.get_tuple({"configurable": {"thread_id": "conv-123"}}) is None

    engine.dispose()


def test_persistent_agent_state_interrupt_resume_rbac_and_proposal_sync(
    client: TestClient, db_session: Session
) -> None:
    admin = User(
        email="admin.p4@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Admin P4",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_tok = client.post(
        "/api/v1/auth/staff/login",
        json={"email": "admin.p4@hospital.example.com", "password": "StaffPass123!"},
    ).json()["access_token"]
    admin_h = {"Authorization": f"Bearer {admin_tok}"}

    dept = client.post(
        "/api/v1/departments", headers=admin_h, json={"code": "CARD", "name": "Cardiology"}
    ).json()
    doc = client.post(
        "/api/v1/doctors",
        headers=admin_h,
        json={
            "doctor_code": "DOC-P4",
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
            "end_time": time(12, 0).isoformat(),
            "slot_duration_minutes": 60,
        },
    )

    tok_a = client.post(
        "/api/v1/auth/register",
        json={"email": "alice.p4@example.com", "password": "Password123!", "full_name": "Alice P4"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/v1/auth/register",
        json={"email": "bob.p4@example.com", "password": "Password123!", "full_name": "Bob P4"},
    ).json()["access_token"]
    alice_h = {"Authorization": f"Bearer {tok_a}"}
    bob_h = {"Authorization": f"Bearer {tok_b}"}

    client.post(
        "/api/v1/patients",
        headers=alice_h,
        json={"first_name": "Alice", "last_name": "P4", "preferred_language": "en"},
    )
    client.post(
        "/api/v1/patients",
        headers=bob_h,
        json={"first_name": "Bob", "last_name": "P4", "preferred_language": "en"},
    )

    conv_id = client.post(
        "/api/v1/assistant/conversations",
        headers=alice_h,
        json={"language": "en"},
    ).json()["id"]

    # Turn 1 + Turn 2: Incomplete booking stages doctor in persistent AgentExecutionState
    client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "Book an appointment."},
    )
    client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "Dr. Sharma."},
    )

    # Interrupt conversation before completing date/time selection
    inter = client.post(f"/api/v1/assistant/conversations/{conv_id}/interrupt", headers=alice_h)
    assert inter.status_code == 200
    assert inter.json()["status"] == "interrupted"

    # RBAC check: Bob must get 403 inspecting Alice's agent state
    assert (
        client.get(f"/api/v1/assistant/conversations/{conv_id}/state", headers=bob_h).status_code
        == 403
    )

    # Alice inspects her saved execution state and verifies LangGraph checkpoints exist
    state_resp = client.get(
        f"/api/v1/assistant/conversations/{conv_id}/state", headers=alice_h
    )
    assert state_resp.status_code == 200
    state_data = state_resp.json()
    assert state_data["current_intent"] == "book_appointment"
    assert state_data["extracted_entities_json"]["_doctor_name"] == "Dr. Sharma"
    assert state_data["last_checkpoint_id"] is not None

    ck_rows = db_session.scalars(
        select(AgentCheckpoint).where(AgentCheckpoint.thread_id == conv_id)
    ).all()
    assert len(ck_rows) >= 2

    # Resume conversation and provide date & time -> creates pending proposal & syncs state
    client.post("/api/v1/assistant/conversations", headers=alice_h, json={})
    t3 = client.post(
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=alice_h,
        json={"content": "2026-12-18 at 11 AM."},
    )
    assert t3.status_code == 201
    proposal = t3.json()["assistant_message"]["action_proposal"]
    assert proposal is not None

    state_after = client.get(
        f"/api/v1/assistant/conversations/{conv_id}/state", headers=alice_h
    ).json()
    assert state_after["approval_status"] == "awaiting_confirmation"
    assert state_after["pending_proposal_id"] == proposal["id"]
    assert state_after["pending_action_json"]["doctor_name"] == "Dr. Sharma"

    # Confirm via UI proposal endpoint -> synchronizes AgentExecutionState seamlessly
    confirm_resp = client.post(
        f"/api/v1/assistant/proposals/{proposal['id']}/confirm", headers=alice_h
    )
    assert confirm_resp.status_code == 200

    db_row = db_session.scalar(
        select(AgentExecutionState).where(
            AgentExecutionState.conversation_id == UUID(conv_id)
        )
    )
    assert db_row is not None
    assert db_row.approval_status == "executed"
    assert db_row.pending_action_json is None
    assert db_row.last_successful_operation == "confirm_appointment_booking"
