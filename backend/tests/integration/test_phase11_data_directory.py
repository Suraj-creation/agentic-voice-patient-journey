from datetime import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.modules.auth.models import User, UserRole
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor, DoctorAvailability
from app.modules.doctors.service import DoctorService
from app.scripts import seed_directory, seed_staff


@pytest.fixture()
def seeded(db_session: Session) -> Session:
    seed_directory.seed(db_session)
    return db_session


def _count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_seed_directory_is_rich_and_idempotent(db_session: Session) -> None:
    first = seed_directory.seed(db_session)
    assert first["departments"] == len(seed_directory.DEPARTMENTS) == 20
    assert first["doctors"] == len(seed_directory.DOCTORS)
    counts = (
        _count(db_session, Department),
        _count(db_session, Doctor),
        _count(db_session, DoctorAvailability),
    )
    assert seed_directory.seed(db_session) == {"departments": 0, "doctors": 0, "availabilities": 0}
    assert counts == (
        _count(db_session, Department),
        _count(db_session, Doctor),
        _count(db_session, DoctorAvailability),
    )

    depts = {d.code: d for d in db_session.scalars(select(Department))}
    service_codes = {"EMERG", "RADIO", "LAB", "PHARM"}
    for code, dept in depts.items():
        assert dept.description and dept.floor_location and dept.symptom_keywords
        assert 7 <= len(dept.symptom_keywords) <= 20
        assert dept.is_opd == (code not in service_codes)
    doctors = list(db_session.scalars(select(Doctor)))
    per_dept: dict[str, int] = {}
    for doc in doctors:
        per_dept[doc.department.code] = per_dept.get(doc.department.code, 0) + 1
        assert doc.qualifications and doc.bio and doc.years_experience and doc.room
        assert doc.languages and doc.consultation_fee
        assert 8 <= len(doc.conditions_treated) <= 15, doc.doctor_code
        assert set(doc.consultation_modes) <= {"in_person", "video", "phone"}
        assert 3 <= doc.bio.replace("Dr.", "Dr").count(".") <= 4, doc.doctor_code
    assert set(per_dept) == set(depts) - service_codes
    assert all(2 <= n <= 3 for n in per_dept.values())
    assert any(
        d.doctor_code == "DOC-CARDIO-01" and d.full_name == "Dr. Ananya Rao" for d in doctors
    )
    assert seed_directory.HOSPITAL_NAME == "Purposive Multispeciality Hospital"


def test_seed_enriches_legacy_rows_and_keeps_admin_edits(db_session: Session) -> None:
    # State left by the original seed: bare doctor with Mon-Sat 9-12 / 14-17 windows.
    dept = Department(
        code="CARDIO", name="Cardiology", description="Heart and blood-vessel care, ECG and echo.",
        floor_location="Floor 2, Block A",
    )  # fmt: skip
    db_session.add(dept)
    db_session.flush()
    legacy = Doctor(
        doctor_code="DOC-CARDIO-01", department_id=dept.id, full_name="Dr. Ananya Rao",
        specialisation="Cardiology",
    )  # fmt: skip
    edited = Doctor(
        doctor_code="DOC-CARDIO-02", department_id=dept.id, full_name="Dr. Vikram Mehta",
        specialisation="Cardiology", bio="Admin wrote this.",
    )  # fmt: skip
    db_session.add_all([legacy, edited])
    db_session.flush()
    for doc in (legacy, edited):
        for day in range(6):
            for start, end in [(time(9, 0), time(12, 0)), (time(14, 0), time(17, 0))]:
                db_session.add(
                    DoctorAvailability(
                        doctor_id=doc.id, day_of_week=day, start_time=start, end_time=end
                    )
                )
    # Admin trimmed Vikram's schedule to a single window.
    db_session.flush()
    for w in db_session.scalars(
        select(DoctorAvailability).where(DoctorAvailability.doctor_id == edited.id)
    ).all()[1:]:
        db_session.delete(w)
    db_session.commit()

    seed_directory.seed(db_session)
    db_session.refresh(dept)
    db_session.refresh(legacy)
    db_session.refresh(edited)
    assert dept.floor_location == "Block A, 2nd floor" and "Heart" in dept.description
    assert dept.symptom_keywords
    assert legacy.bio and legacy.conditions_treated and legacy.consultation_fee == 1200
    assert edited.bio == "Admin wrote this."  # never overwritten
    windows = lambda d: db_session.scalars(  # noqa: E731
        select(DoctorAvailability).where(DoctorAvailability.doctor_id == d.id)
    ).all()
    assert {w.day_of_week for w in windows(legacy)} == {
        0,
        1,
        3,
        4,
        2,
    }  # new schedule, not Mon-Sat x2
    assert len(windows(edited)) == 1  # admin-trimmed schedule kept


def test_find_for_symptoms(seeded: Session) -> None:
    def top(text: str, limit: int = 3):
        return DoctorService.find_for_symptoms(seeded, text=text, limit=limit)

    doc, dept, matched = top("I have knee pain")[0]
    assert dept.code == "ORTHO" and "knee pain" in matched
    assert top("I have knee pain")[0][0].doctor_code == "DOC-ORTHO-01"
    assert top("my knee hurts")[0][1].code == "ORTHO"
    assert top("skin rash")[0][1].code == "DERM"
    assert top("chest pain")[0][1].code == "CARDIO"
    assert top("burning while passing urine")[0][1].code == "NEPHURO"
    assert top("my child has a fever")[0][1].code == "PEDS"
    assert len(top("knee pain", limit=2)) == 2
    assert top("xyzzy plugh") == [] and top("") == [] and top("knee pain", limit=0) == []
    # service departments and inactive doctors never come back
    assert all(d.is_active and dept.is_opd for d, dept, _ in top("emergency x-ray blood test pain"))
    for d, _, _ in top("knee pain", limit=10):
        if d.department.code == "ORTHO":
            d.is_active = False
    seeded.commit()
    assert all(dept.code != "ORTHO" for _, dept, _ in top("knee pain", limit=10))


def test_find_for_symptoms_ignores_generic_pain_word(seeded: Session) -> None:
    # "pain" alone must not drag in every department.
    codes = {
        dept.code for _, dept, _ in DoctorService.find_for_symptoms(seeded, text="pain", limit=50)
    }
    assert codes == set()


def test_doctor_directory_api_returns_profile_fields(client: TestClient, seeded: Session) -> None:
    seeded.add(
        User(
            email="p@h.example.com",
            password_hash=hash_password("x"),
            full_name="P",
            role=UserRole.PATIENT,
        )
    )
    seeded.commit()
    from app.core.security import create_access_token

    user = seeded.scalar(select(User))
    token = create_access_token(user_id=user.id, role="patient")
    rows = client.get("/api/v1/doctors", headers={"Authorization": f"Bearer {token}"}).json()
    assert len(rows) == len(seed_directory.DOCTORS)
    one = next(r for r in rows if r["doctor_code"] == "DOC-ORTHO-01")
    for key in (
        "qualifications", "bio", "years_experience", "languages", "conditions_treated",
        "consultation_modes", "consultation_fee", "room",
    ):  # fmt: skip
        assert one[key], key
    depts = client.get("/api/v1/departments", headers={"Authorization": f"Bearer {token}"}).json()
    assert all("symptom_keywords" in d and "is_opd" in d for d in depts)


def test_seed_staff_idempotent_and_never_overwrites(seeded: Session, tmp_path) -> None:
    creds = tmp_path / "creds.txt"
    created = seed_staff.seed(seeded, creds)
    assert created == 3 + len(seed_staff.ORIGINAL_DOCTOR_CODES) == 12
    lines = creds.read_text().splitlines()
    assert len(lines) == 12
    by_email = {ln.split()[0]: ln.split()[1] for ln in lines}
    assert "admin@purposive-hospital.example.com" in by_email

    admin = seeded.scalar(select(User).where(User.role == UserRole.ADMIN))
    assert admin.full_name == "Hospital Administrator"
    assert verify_password(by_email[admin.email], admin.password_hash)
    assert by_email[admin.email] not in admin.password_hash
    linked = seeded.scalars(select(Doctor).where(Doctor.user_id.is_not(None))).all()
    assert {d.doctor_code for d in linked} == set(seed_staff.ORIGINAL_DOCTOR_CODES)
    roles = {u.role for u in seeded.scalars(select(User))}
    assert roles == {UserRole.ADMIN, UserRole.RECEPTIONIST, UserRole.NURSE, UserRole.DOCTOR}

    # second run: nothing created, file untouched, password hash untouched
    before = admin.password_hash
    assert seed_staff.seed(seeded, creds) == 0
    assert creds.read_text().splitlines() == lines
    seeded.refresh(admin)
    assert admin.password_hash == before
    assert _count(seeded, User) == 12
