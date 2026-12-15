# ruff: noqa: E501
from datetime import datetime, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hospital_time import to_hospital
from app.core.security import hash_password
from app.modules.admin.models import AuditEvent
from app.modules.appointments.models import Appointment
from app.modules.auth.models import User, UserRole
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor
from app.modules.patients.models import Patient

API = "/api/v1/admin"
PW = "StaffPass123!"


def _user(db: Session, email: str, role: UserRole) -> User:
    user = User(
        email=email, password_hash=hash_password(PW), full_name=email.split("@")[0].title(),
        role=role, is_active=True,
    )  # fmt: skip
    db.add(user)
    db.commit()
    return user


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": PW})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture()
def admin_h(client: TestClient, db_session: Session) -> dict[str, str]:
    _user(db_session, "admin@h.example.com", UserRole.ADMIN)
    return _login(client, "admin@h.example.com")


def _dept(client: TestClient, h: dict, code: str = "CARD", name: str = "Cardiology") -> dict:
    r = client.post(
        f"{API}/departments",
        headers=h,
        json={"code": code, "name": name, "symptom_keywords": ["chest pain", " Chest Pain "]},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _doctor(client: TestClient, h: dict, dept_id: str, code: str = "DOC-T-01") -> dict:
    r = client.post(
        f"{API}/doctors",
        headers=h,
        json={
            "doctor_code": code,
            "department_id": dept_id,
            "full_name": "Dr. Test One",
            "specialisation": "Cardiology",
            "conditions_treated": ["Chest Pain"],
            "consultation_modes": ["video", "in_person"],
            "languages": ["English"],
            "consultation_fee": 700,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_non_admin_forbidden_and_anonymous_unauthorized(
    client: TestClient, db_session: Session
) -> None:
    paths = [
        "/overview", "/departments", "/doctors", "/patients", "/appointments", "/users",
        "/audit", "/system",
    ]  # fmt: skip
    for path in paths:
        assert client.get(API + path).status_code == 401
    for email, role in [
        ("rec@h.example.com", UserRole.RECEPTIONIST),
        ("doc@h.example.com", UserRole.DOCTOR),
        ("nurse@h.example.com", UserRole.NURSE),
        ("pat@h.example.com", UserRole.PATIENT),
    ]:
        _user(db_session, email, role)
        h = _login(client, email)
        for path in paths:
            assert client.get(API + path, headers=h).status_code == 403, (email, path)
        assert client.post(f"{API}/users", headers=h, json={}).status_code == 403
        assert client.put(f"{API}/doctors/x/availability", headers=h, json=[]).status_code in (
            403,
            422,
        )


def test_department_crud_and_audit(client: TestClient, admin_h: dict, db_session: Session) -> None:
    dept = _dept(client, admin_h)
    assert dept["symptom_keywords"] == ["chest pain"]  # lower-cased, de-duplicated
    assert dept["is_opd"] is True
    assert (
        client.post(
            f"{API}/departments", headers=admin_h, json={"code": "CARD", "name": "Other"}
        ).status_code
        == 409
    )

    r = client.patch(
        f"{API}/departments/{dept['id']}",
        headers=admin_h,
        json={"description": "Heart care", "floor_location": "Block A, 2nd floor", "is_opd": False},
    )
    assert r.status_code == 200 and r.json()["description"] == "Heart care"
    assert r.json()["is_opd"] is False
    assert (
        client.patch(
            f"{API}/departments/{dept['id']}", headers=admin_h, json={"name": None}
        ).status_code
        == 422
    )
    assert [d["code"] for d in client.get(f"{API}/departments", headers=admin_h).json()] == ["CARD"]

    doc = _doctor(client, admin_h, dept["id"])
    assert doc["department_name"] == "Cardiology"
    # department with a doctor cannot be deleted
    assert client.delete(f"{API}/departments/{dept['id']}", headers=admin_h).status_code == 409
    empty = _dept(client, admin_h, code="EMPTY", name="Empty Dept")
    assert client.delete(f"{API}/departments/{empty['id']}", headers=admin_h).status_code == 204
    assert client.delete(f"{API}/departments/{empty['id']}", headers=admin_h).status_code == 404

    actions = [(a.action, a.entity) for a in db_session.scalars(select(AuditEvent)).all()]
    assert ("create", "department") in actions
    assert ("update", "department") in actions
    assert ("delete", "department") in actions
    assert ("create", "doctor") in actions


def test_doctor_patch_and_availability_replace(
    client: TestClient, admin_h: dict, db_session: Session
) -> None:
    dept = _dept(client, admin_h)
    doc = _doctor(client, admin_h, dept["id"])
    assert doc["conditions_treated"] == ["chest pain"]  # lower-cased on create
    assert (
        client.get(f"{API}/doctors", headers=admin_h, params={"q": "test"}).json()[0]["id"]
        == doc["id"]
    )

    r = client.patch(
        f"{API}/doctors/{doc['id']}",
        headers=admin_h,
        json={
            "bio": "A cardiologist.",
            "years_experience": 12,
            "consultation_modes": ["phone"],
            "conditions_treated": ["Palpitations", "palpitations"],
            "is_active": False,
            "room": "OPD Block A, Room 204",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["is_active"] is False and body["consultation_modes"] == ["phone"]
    assert body["conditions_treated"] == ["palpitations"] and body["room"].endswith("204")
    assert (
        client.patch(
            f"{API}/doctors/{doc['id']}", headers=admin_h, json={"consultation_modes": ["fax"]}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"{API}/doctors/{doc['id']}", headers=admin_h, json={"full_name": None}
        ).status_code
        == 422
    )
    assert [
        d["id"]
        for d in client.get(f"{API}/doctors", headers=admin_h, params={"is_active": "true"}).json()
    ] == []

    url = f"{API}/doctors/{doc['id']}/availability"
    assert client.get(url, headers=admin_h).json() == []
    win = lambda day, s, e: {"day_of_week": day, "start_time": s, "end_time": e}  # noqa: E731
    r = client.put(
        url, headers=admin_h, json=[win(0, "09:00:00", "12:00:00"), win(2, "14:00:00", "17:00:00")]
    )
    assert r.status_code == 200 and len(r.json()) == 2
    # replace-all: previous windows are gone
    r = client.put(url, headers=admin_h, json=[win(4, "10:00:00", "13:00:00")])
    assert [w["day_of_week"] for w in client.get(url, headers=admin_h).json()] == [4]
    # validation: overlap, bad order, duplicate window all rejected and nothing changes
    assert (
        client.put(
            url,
            headers=admin_h,
            json=[win(1, "09:00:00", "12:00:00"), win(1, "11:00:00", "13:00:00")],
        ).status_code
        == 422
    )
    assert (
        client.put(url, headers=admin_h, json=[win(1, "12:00:00", "09:00:00")]).status_code == 422
    )
    assert (
        client.put(
            url,
            headers=admin_h,
            json=[win(1, "09:00:00", "12:00:00"), win(1, "09:00:00", "12:00:00")],
        ).status_code
        == 422
    )
    assert [w["day_of_week"] for w in client.get(url, headers=admin_h).json()] == [4]
    assert client.put(url, headers=admin_h, json=[]).json() == []
    assert (
        client.get(
            f"{API}/doctors/{'0' * 8}-0000-0000-0000-{'0' * 12}/availability", headers=admin_h
        ).status_code
        == 404
    )

    actions = {a.action for a in db_session.scalars(select(AuditEvent)).all()}
    assert {"replace_availability", "update"} <= actions


def test_user_management(client: TestClient, admin_h: dict, db_session: Session) -> None:
    dept = _dept(client, admin_h)
    doc = _doctor(client, admin_h, dept["id"])
    r = client.post(
        f"{API}/users",
        headers=admin_h,
        json={
            "email": "New.Doc@h.example.com",
            "full_name": "New Doc",
            "role": "doctor",
            "doctor_id": doc["id"],
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["user"]["email"] == "new.doc@h.example.com"
    temp = created["temporary_password"]
    assert len(temp) >= 12 and "password_hash" not in created["user"]
    # the doctor profile is linked and the temp password logs in
    assert db_session.scalar(select(Doctor.user_id).where(Doctor.id == UUID(doc["id"]))) is not None
    login = client.post(
        "/api/v1/auth/staff/login", json={"email": "new.doc@h.example.com", "password": temp}
    )
    assert login.status_code == 200

    # duplicates, patient role, doctor_id with non-doctor role
    body = {"email": "new.doc@h.example.com", "full_name": "Dup Doc", "role": "nurse"}
    assert client.post(f"{API}/users", headers=admin_h, json=body).status_code == 409
    body = {"email": "p@h.example.com", "full_name": "A Patient", "role": "patient"}
    assert client.post(f"{API}/users", headers=admin_h, json=body).status_code == 422
    body = {
        "email": "n@h.example.com",
        "full_name": "A Nurse",
        "role": "nurse",
        "doctor_id": doc["id"],
    }
    assert client.post(f"{API}/users", headers=admin_h, json=body).status_code == 422

    uid = created["user"]["id"]
    r = client.patch(
        f"{API}/users/{uid}", headers=admin_h, json={"role": "nurse", "is_active": False}
    )
    assert r.status_code == 200 and r.json()["role"] == "nurse" and r.json()["is_active"] is False
    # deactivated user can no longer log in
    assert (
        client.post(
            "/api/v1/auth/staff/login", json={"email": "new.doc@h.example.com", "password": temp}
        ).status_code
        == 401
    )

    # cannot deactivate / demote self; cannot make a patient a staff role
    me = next(u for u in client.get(f"{API}/users", headers=admin_h).json() if u["role"] == "admin")
    assert (
        client.patch(
            f"{API}/users/{me['id']}", headers=admin_h, json={"is_active": False}
        ).status_code
        == 409
    )
    assert (
        client.patch(f"{API}/users/{me['id']}", headers=admin_h, json={"role": "nurse"}).status_code
        == 409
    )
    pat = _user(db_session, "pat@h.example.com", UserRole.PATIENT)
    assert (
        client.patch(f"{API}/users/{pat.id}", headers=admin_h, json={"role": "nurse"}).status_code
        == 422
    )
    assert (
        client.patch(
            f"{API}/users/{pat.id}", headers=admin_h, json={"is_active": False}
        ).status_code
        == 200
    )

    # staff list excludes patients by default
    emails = {u["email"] for u in client.get(f"{API}/users", headers=admin_h).json()}
    assert "pat@h.example.com" not in emails
    with_pat = client.get(
        f"{API}/users", headers=admin_h, params={"include_patients": "true"}
    ).json()
    assert "pat@h.example.com" in {u["email"] for u in with_pat}

    audit = client.get(f"{API}/audit", headers=admin_h, params={"entity": "user"}).json()
    assert {a["action"] for a in audit} == {"create", "update"}
    assert all(a["actor_email"] == "admin@h.example.com" for a in audit)
    # the temporary password never reaches the audit log
    assert not any(temp in a["summary"] for a in audit)


def test_overview_patients_appointments_system(
    client: TestClient, admin_h: dict, db_session: Session
) -> None:
    dept = _dept(client, admin_h)
    doc = _doctor(client, admin_h, dept["id"])
    patient = Patient(
        patient_code="PT-1", first_name="Asha", last_name="Verma", email="asha@example.com"
    )
    db_session.add(patient)
    db_session.commit()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    db_session.add(
        Appointment(
            patient_id=patient.id, doctor_id=UUID(doc["id"]), scheduled_at=now, duration_minutes=30
        )
    )
    db_session.commit()

    ov = client.get(f"{API}/overview", headers=admin_h)
    assert ov.status_code == 200, ov.text
    data = ov.json()
    assert data["counts"]["patients"] == 1 and data["counts"]["doctors"] == 1
    assert data["counts"]["departments"] == 1 and data["counts"]["staff_users"] == 1
    assert data["appointments_today"] == 1
    assert (
        len(data["appointments_per_day"]) == 14 and data["appointments_per_day"][-1]["count"] == 1
    )
    assert data["appointments_by_department"] == [{"name": "Cardiology", "count": 1}]
    assert data["registrations_by_status"] == {"pending": 0, "verified": 0, "rejected": 0}
    for key in (
        "open_care_tasks_by_queue",
        "escalated_tasks",
        "unpaid_invoice_total",
        "lab_results_awaiting_release",
    ):
        assert key in data

    pts = client.get(f"{API}/patients", headers=admin_h, params={"q": "asha ver"}).json()
    assert [p["patient_code"] for p in pts] == ["PT-1"]
    assert client.get(f"{API}/patients", headers=admin_h, params={"q": "zzz"}).json() == []

    day = to_hospital(now).date().isoformat()
    appts = client.get(f"{API}/appointments", headers=admin_h, params={"date": day}).json()
    assert len(appts) == 1 and appts[0]["doctor_name"] == "Dr. Test One"
    assert appts[0]["patient_name"] == "Asha Verma" and appts[0]["department_name"] == "Cardiology"
    assert (
        client.get(f"{API}/appointments", headers=admin_h, params={"date": "2001-01-01"}).json()
        == []
    )
    assert (
        client.get(f"{API}/appointments", headers=admin_h, params={"status": "cancelled"}).json()
        == []
    )
    assert (
        len(
            client.get(
                f"{API}/appointments",
                headers=admin_h,
                params={"doctor_id": doc["id"], "status": "confirmed"},
            ).json()
        )
        == 1
    )

    sysinfo = client.get(f"{API}/system", headers=admin_h).json()
    assert sysinfo["database_dialect"] == "sqlite"
    assert (
        sysinfo["table_row_counts"]["doctors"] == 1
        and sysinfo["table_row_counts"]["audit_events"] >= 1
    )
    assert sysinfo["knowledge_document_count"] == 0
    assert "password" not in str(sysinfo).lower() and "secret" not in str(sysinfo).lower()
    assert db_session.scalar(select(Department.id)) is not None
