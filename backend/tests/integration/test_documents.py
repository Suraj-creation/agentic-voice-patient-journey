from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription, PrescriptionStatus

URL = "/api/v1/documents"


def _patient(db: Session, tag: str) -> tuple[User, Patient]:
    u = User(email=f"{tag}@d.example.com", password_hash="x", full_name=tag, role=UserRole.PATIENT)
    db.add(u)
    db.flush()
    p = Patient(patient_code=tag.upper(), user_id=u.id, first_name=tag, last_name="Test")
    db.add(p)
    db.flush()
    return u, p


def _h(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id=user.id, role=user.role.value)}"}


def _lab(db: Session, p: Patient, *, release: bool) -> LabOrder:
    o = LabOrder(
        patient_id=p.id,
        test_name="Lipid Profile",
        status=LabOrderStatus.RELEASED if release else LabOrderStatus.RESULTED,
    )
    o.results.append(
        LabResult(
            analyte="LDL",
            value="138",
            unit="mg/dL",
            reference_range="< 100",
            flag="high",
            released_at=utc_now() if release else None,
        )
    )
    db.add(o)
    db.flush()
    return o


@pytest.fixture()
def world(db_session: Session):
    db = db_session
    u1, p1 = _patient(db, "asha")
    u2, p2 = _patient(db, "ben")
    staff = User(email="n@d.example.com", password_hash="x", full_name="N", role=UserRole.NURSE)
    db.add(staff)
    lab = _lab(db, p1, release=True)
    hidden = _lab(db, p1, release=False)
    rx = Prescription(
        patient_id=p1.id,
        status=PrescriptionStatus.DISPENSED,
        items=[{"drug": "Atorvastatin", "strength": "10 mg", "quantity": 30}],
    )
    inv = Invoice(
        patient_id=p1.id,
        items=[{"description": "Consult", "amount": 1000}],
        total=1000,
        insurance_covered=400,
        patient_due=600,
        due_date=date.today(),
    )
    db.add_all([rx, inv])
    db.commit()
    return {"u1": u1, "u2": u2, "staff": staff, "lab": lab, "hidden": hidden, "rx": rx, "inv": inv}


@pytest.mark.parametrize(
    ("kind", "key"), [("lab", "lab"), ("prescription", "rx"), ("invoice", "inv")]
)
def test_patient_downloads_own_pdf(client: TestClient, world, kind: str, key: str) -> None:
    res = client.get(f"{URL}/{kind}/{world[key].id}.pdf", headers=_h(world["u1"]))
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert "attachment" in res.headers["content-disposition"]
    assert res.content.startswith(b"%PDF")


@pytest.mark.parametrize(
    ("kind", "key"), [("lab", "lab"), ("prescription", "rx"), ("invoice", "inv")]
)
def test_other_patient_gets_404(client: TestClient, world, kind: str, key: str) -> None:
    res = client.get(f"{URL}/{kind}/{world[key].id}.pdf", headers=_h(world["u2"]))
    assert res.status_code == 404


def test_unreleased_lab_is_404(client: TestClient, world) -> None:
    res = client.get(f"{URL}/lab/{world['hidden'].id}.pdf", headers=_h(world["u1"]))
    assert res.status_code == 404


def test_staff_forbidden(client: TestClient, world) -> None:
    res = client.get(f"{URL}/lab/{world['lab'].id}.pdf", headers=_h(world["staff"]))
    assert res.status_code == 403
    assert client.get(f"{URL}/lab/{world['lab'].id}.pdf").status_code == 401
