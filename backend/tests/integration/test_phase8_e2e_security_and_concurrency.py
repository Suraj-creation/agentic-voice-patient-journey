from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.rate_limit import ai_rate_limiter
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.modules.auth.models import User, UserRole


def test_security_auth_jwt_sqli_cors_and_rate_limiting(
    client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    # 1. Registration & Argon2id hashing + invalid/deactivated login rejection
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "sec.patient@example.com",
            "password": "StrongPassword123!",
            "full_name": "Security Test",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    stored_user = db_session.scalar(
        select(User).where(User.email == "sec.patient@example.com")
    )
    assert stored_user is not None
    assert stored_user.password_hash.startswith("$argon2id$")
    assert "password_hash" not in reg.json()["user"]

    # Wrong password -> 401 without leaking details
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "sec.patient@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Tampered & expired JWT -> 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}tampered"}
        ).status_code
        == 401
    )
    expired_token = jwt.encode(
        {
            "sub": str(stored_user.id),
            "role": "patient",
            "type": "access",
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
        },
        test_settings.JWT_SECRET_KEY,
        algorithm=test_settings.JWT_ALGORITHM,
    )
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
        ).status_code
        == 401
    )

    # Inactive user rejected
    stored_user.is_active = False
    db_session.commit()
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )
    stored_user.is_active = True
    db_session.commit()

    # 2. SQL Injection protection on search & RAG query
    admin = User(
        email="sec.admin@hospital.example.com",
        password_hash=hash_password("StaffPass123!"),
        full_name="Security Admin",
        role=UserRole.ADMIN,
    )
    db_session.add(admin)
    db_session.commit()
    admin_tok = create_access_token(user_id=admin.id, role=admin.role.value)
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    pat_h = {"Authorization": f"Bearer {token}"}

    sqli_search = client.get(
        "/api/v1/patients/search?q=' OR '1'='1; DROP TABLE users;--", headers=admin_h
    )
    assert sqli_search.status_code == 200
    assert sqli_search.json() == []

    sqli_rag = client.post(
        "/api/v1/knowledge/query",
        headers=pat_h,
        json={"query": "'; DROP TABLE knowledge_chunks;--"},
    )
    assert sqli_rag.status_code == 200
    assert sqli_rag.json()["sufficient_evidence"] is False

    # 3. CORS allows configured origin only
    preflight_ok = client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert preflight_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    preflight_bad = client.options(
        "/api/v1/health",
        headers={"Origin": "https://evil.example.org", "Access-Control-Request-Method": "GET"},
    )
    assert preflight_bad.headers.get("access-control-allow-origin") is None

    # 4. AI endpoint rate limiting returns 429 after limit reached
    ai_rate_limiter.reset()
    limited_settings = Settings(
        ENVIRONMENT="test",
        DATABASE_URL="sqlite+pysqlite:///:memory:",
        CORS_ORIGINS="http://localhost:5173",
        JWT_SECRET_KEY=test_settings.JWT_SECRET_KEY,
        AI_RATE_LIMIT_REQUESTS=2,
        AI_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    limited_app = create_app(limited_settings)

    def _override_db():
        yield db_session

    limited_app.dependency_overrides[get_db] = _override_db
    with TestClient(limited_app) as limited_client:
        r1 = limited_client.post(
            "/api/v1/knowledge/query", headers=pat_h, json={"query": "visiting hours"}
        )
        r2 = limited_client.post(
            "/api/v1/knowledge/query", headers=pat_h, json={"query": "visiting hours"}
        )
        r3 = limited_client.post(
            "/api/v1/knowledge/query", headers=pat_h, json={"query": "visiting hours"}
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert "retry_after_seconds" in r3.json()


def test_concurrent_appointment_booking_prevents_double_booking(tmp_path) -> None:
    db_file = tmp_path / "concurrency.db"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False, "timeout": 30})
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    settings = Settings(
        ENVIRONMENT="test",
        DATABASE_URL=db_url,
        CORS_ORIGINS="http://localhost:5173",
        JWT_SECRET_KEY="test-only-secret-key-with-at-least-32-characters",
    )
    app = create_app(settings)

    def override_db():
        with SessionMaker() as sess:
            yield sess

    app.dependency_overrides[get_db] = override_db

    with SessionMaker() as seed_db:
        admin = User(
            email="conc.admin@hospital.example.com",
            password_hash=hash_password("StaffPass123!"),
            full_name="Conc Admin",
            role=UserRole.ADMIN,
        )
        seed_db.add(admin)
        seed_db.commit()
        admin_tok = create_access_token(user_id=admin.id, role=admin.role.value)

    with TestClient(app) as client:
        admin_h = {"Authorization": f"Bearer {admin_tok}"}
        dept = client.post(
            "/api/v1/departments", headers=admin_h, json={"code": "CARDIO", "name": "Cardiology"}
        ).json()
        doc = client.post(
            "/api/v1/doctors",
            headers=admin_h,
            json={
                "doctor_code": "DOC-CONC",
                "department_id": dept["id"],
                "full_name": "Dr. Concurrent",
                "specialisation": "Cardiology",
            },
        ).json()
        target_day = date.today() + timedelta(days=4)
        client.post(
            f"/api/v1/doctors/{doc['id']}/availability",
            headers=admin_h,
            json={
                "doctor_id": doc["id"],
                "day_of_week": target_day.weekday(),
                "start_time": time(10, 0).isoformat(),
                "end_time": time(11, 0).isoformat(),
                "slot_duration_minutes": 30,
            },
        )

        patient_headers: list[dict[str, str]] = []
        for idx in range(4):
            tok = client.post(
                "/api/v1/auth/register",
                json={
                    "email": f"race{idx}@example.com",
                    "password": "Password123!",
                    "full_name": f"Race Patient {idx}",
                },
            ).json()["access_token"]
            hdr = {"Authorization": f"Bearer {tok}"}
            client.post(
                "/api/v1/patients",
                headers=hdr,
                json={"first_name": "Race", "last_name": f"P{idx}", "preferred_language": "en"},
            )
            patient_headers.append(hdr)

        slots = client.get(
            f"/api/v1/appointments/slots?target_date={target_day.isoformat()}&doctor_id={doc['id']}",
            headers=patient_headers[0],
        ).json()
        contested_slot = slots[0]["scheduled_at"]

        def _attempt_book(hdr: dict[str, str]) -> int:
            with TestClient(app) as c:
                return c.post(
                    "/api/v1/appointments",
                    headers=hdr,
                    json={"doctor_id": doc["id"], "scheduled_at": contested_slot},
                ).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(_attempt_book, patient_headers))

        assert statuses.count(201) == 1
        assert statuses.count(409) == 3

    engine.dispose()


def test_e2e_synthetic_patient_10_step_journey_and_session_persistence(tmp_path) -> None:
    db_file = tmp_path / "e2e_persistent.db"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    settings = Settings(
        ENVIRONMENT="test",
        DATABASE_URL=db_url,
        CORS_ORIGINS="http://localhost:5173",
        JWT_SECRET_KEY="test-only-secret-key-with-at-least-32-characters",
    )

    def _build_app():
        a = create_app(settings)

        def override_db():
            with SessionMaker() as sess:
                yield sess

        a.dependency_overrides[get_db] = override_db
        return a

    with SessionMaker() as seed_db:
        admin = User(
            email="e2e.admin@hospital.example.com",
            password_hash=hash_password("StaffPass123!"),
            full_name="E2E Admin",
            role=UserRole.ADMIN,
        )
        doctor_user = User(
            email="e2e.doctor@hospital.example.com",
            password_hash=hash_password("StaffPass123!"),
            full_name="Dr. Elena Vance",
            role=UserRole.DOCTOR,
        )
        seed_db.add_all([admin, doctor_user])
        seed_db.commit()
        admin_tok = create_access_token(user_id=admin.id, role=admin.role.value)
        doc_tok = create_access_token(user_id=doctor_user.id, role=doctor_user.role.value)
        doctor_user_id = str(doctor_user.id)

    appt_day = date.today() + timedelta(days=2)

    # Browser Session 1: setup + Steps 1-10
    with TestClient(_build_app()) as client:
        admin_h = {"Authorization": f"Bearer {admin_tok}"}
        doc_h = {"Authorization": f"Bearer {doc_tok}"}

        dept = client.post(
            "/api/v1/departments", headers=admin_h, json={"code": "CARDIO", "name": "Cardiology"}
        ).json()
        doc = client.post(
            "/api/v1/doctors",
            headers=admin_h,
            json={
                "doctor_code": "DOC-E2E",
                "user_id": doctor_user_id,
                "department_id": dept["id"],
                "full_name": "Dr. Elena Vance",
                "specialisation": "Cardiology",
            },
        ).json()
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

        # 1. Register synthetic patient
        reg_user = client.post(
            "/api/v1/auth/register",
            json={
                "email": "maya.e2e@example.com",
                "password": "Password123!",
                "full_name": "Maya Sharma",
            },
        )
        assert reg_user.status_code == 201

        # 2. Log in
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "maya.e2e@example.com", "password": "Password123!"},
        )
        assert login_res.status_code == 200
        pat_h = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
        patient = client.post(
            "/api/v1/patients",
            headers=pat_h,
            json={"first_name": "Maya", "last_name": "Sharma", "preferred_language": "en"},
        ).json()
        journey = client.post("/api/v1/journeys", headers=pat_h, json={}).json()
        j_id = journey["id"]

        # 3. Ask AI assistant to find a cardiologist
        conv = client.post(
            "/api/v1/assistant/conversations",
            headers=pat_h,
            json={"journey_id": j_id},
        ).json()
        t_doc = client.post(
            f"/api/v1/assistant/conversations/{conv['id']}/messages",
            headers=pat_h,
            json={"content": "Find a cardiologist"},
        ).json()
        assert "Dr. Elena Vance" in t_doc["assistant_message"]["content"]

        # 4. View available appointment slots
        slots = client.get(
            f"/api/v1/appointments/slots?target_date={appt_day.isoformat()}&doctor_id={doc['id']}",
            headers=pat_h,
        ).json()
        assert len(slots) >= 1

        # 5. Ask AI to book & confirm appointment
        t_book = client.post(
            f"/api/v1/assistant/conversations/{conv['id']}/messages",
            headers=pat_h,
            json={"content": f"I want to book an appointment with a cardiologist on {appt_day}"},
        ).json()
        proposal = t_book["assistant_message"]["action_proposal"]
        assert proposal is not None
        conf = client.post(
            f"/api/v1/assistant/proposals/{proposal['id']}/confirm", headers=pat_h
        ).json()
        assert conf["status"] == "executed"
        appt_id = conf["execution_result_json"]["appointment_id"]

        # 6. Complete registration (and staff verification)
        reg_form = client.post(
            "/api/v1/registrations",
            headers=pat_h,
            json={"journey_id": j_id, "submitted_info": {"consent_accepted": True}},
        ).json()
        client.post(
            f"/api/v1/registrations/{reg_form['id']}/verify",
            headers=admin_h,
            json={"verification_status": "verified"},
        )

        # 7. Check in for visit
        visit = client.post(
            "/api/v1/visits/check-in",
            headers=pat_h,
            json={"appointment_id": appt_id, "journey_id": j_id},
        ).json()
        visit_id = visit["id"]

        # 8. Receive simulated queue update & wait-time estimate
        q = client.post(
            "/api/v1/queue/entries",
            headers=admin_h,
            json={"visit_id": visit_id, "department_id": dept["id"]},
        ).json()
        client.patch(
            f"/api/v1/queue/entries/{q['id']}/status",
            headers=admin_h,
            json={"status": "called"},
        )
        pos = client.get(f"/api/v1/queue/position/{visit_id}", headers=pat_h).json()
        assert pos["wait_time_is_synthetic_estimate"] is True

        # 9. View staff-approved discharge information
        dis = client.post(
            "/api/v1/discharge",
            headers=doc_h,
            json={
                "visit_id": visit_id,
                "approved_instructions": "Take 5 mg once daily. Avoid sodium-heavy meals.",
            },
        ).json()
        client.post(
            f"/api/v1/discharge/{dis['id']}/approve",
            headers=doc_h,
            json={"approval_status": "approved"},
        )
        loc_dis = client.get(
            f"/api/v1/discharge/visit/{visit_id}/localized?language=en", headers=pat_h
        ).json()
        assert loc_dis["is_clinically_approved"] is True
        assert "5 mg once daily" in loc_dis["instructions_text"]

        # 10. Follow-up scheduled & simulated follow-up reminder delivered
        fu_day = (date.today() + timedelta(days=14)).isoformat()
        client.post(
            "/api/v1/follow-ups",
            headers=doc_h,
            json={
                "patient_id": patient["id"],
                "visit_id": visit_id,
                "scheduled_date": fu_day,
                "notes": "Follow-up lipid panel check",
            },
        )
        client.post(
            "/api/v1/notifications/dispatch-due?include_future_for_demo=true",
            headers=admin_h,
        )

    # Simulated browser close & reopen: new FastAPI app + fresh login against same persistent DB
    with TestClient(_build_app()) as reopened_client:
        relogin = reopened_client.post(
            "/api/v1/auth/login",
            json={"email": "maya.e2e@example.com", "password": "Password123!"},
        )
        assert relogin.status_code == 200
        fresh_h = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

        persisted_journey = reopened_client.get("/api/v1/journeys/current", headers=fresh_h).json()
        assert persisted_journey["id"] == j_id
        assert persisted_journey["current_stage"] == "FOLLOW_UP"

        persisted_msgs = reopened_client.get(
            f"/api/v1/assistant/conversations/{conv['id']}/messages", headers=fresh_h
        ).json()
        assert len(persisted_msgs) == 4

        persisted_dis = reopened_client.get(
            f"/api/v1/discharge/visit/{visit_id}/localized?language=en", headers=fresh_h
        ).json()
        assert "5 mg once daily" in persisted_dis["instructions_text"]

        persisted_notifs = reopened_client.get("/api/v1/notifications", headers=fresh_h).json()
        notif_types = {n["notification_type"] for n in persisted_notifs}
        assert {
            "appointment_confirmation",
            "appointment_reminder",
            "registration_update",
            "queue_update",
            "discharge_summary",
            "follow_up_reminder",
        }.issubset(notif_types)
        assert all(n["delivery_status"] == "delivered" for n in persisted_notifs)

    engine.dispose()
