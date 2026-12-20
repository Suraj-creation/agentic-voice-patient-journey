import base64
import json
from datetime import date, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.base import utc_now
from app.modules.appointments.models import Appointment, AppointmentStatus
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice
from app.modules.doctors.models import Doctor
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.observability.models import AgentTurnTrace
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription, PrescriptionStatus
from app.scripts import seed_directory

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


def test_appointment_slip_pdf_own_only(client: TestClient, world, db_session: Session) -> None:
    from datetime import timedelta

    from app.modules.appointments.models import Appointment, AppointmentStatus
    from app.modules.departments.models import Department
    from app.modules.doctors.models import Doctor

    dept = Department(name="Cardiology Slip", code="CARD-SLIP")
    db_session.add(dept)
    db_session.flush()
    doc = Doctor(doctor_code="D-SLIP", full_name="Dr. Slip Test", specialisation="Cardiology",
                 department_id=dept.id, room="OPD Block A, Room 201")  # fmt: skip
    db_session.add(doc)
    db_session.flush()
    from sqlalchemy import select

    p1 = db_session.scalar(select(Patient).where(Patient.user_id == world["u1"].id))
    appt = Appointment(patient_id=p1.id, doctor_id=doc.id,
                       scheduled_at=utc_now() + timedelta(days=2),
                       status=AppointmentStatus.CONFIRMED, duration_minutes=20)  # fmt: skip
    db_session.add(appt)
    db_session.commit()
    ok = client.get(f"{URL}/appointment/{appt.id}.pdf", headers=_h(world["u1"]))
    assert ok.status_code == 200 and ok.content.startswith(b"%PDF")
    assert "appointment-slip" in ok.headers["content-disposition"]
    other = client.get(f"{URL}/appointment/{appt.id}.pdf", headers=_h(world["u2"]))
    assert other.status_code == 404


@pytest.mark.parametrize("channel", ["text", "voice", "realtime"])
def test_document_request_to_verified_pdfs(client, db_session, world, channel):
    seed_directory.seed(db_session)
    appt = Appointment(
        patient_id=world["lab"].patient_id,
        doctor_id=db_session.scalar(select(Doctor.id).where(Doctor.doctor_code == "DOC-CARDIO-01")),
        scheduled_at=utc_now() + timedelta(days=4),
        status=AppointmentStatus.CONFIRMED,
        duration_minutes=20,
    )
    db_session.add(appt)
    db_session.commit()
    headers = _h(world["u1"])
    base = "/api/v1/assistant"
    conv = client.post(f"{base}/conversations", headers=headers, json={}).json()["id"]
    path = f"{base}/conversations/{conv}"
    text = "Download my lab report, prescription, invoice and appointment slip"
    if channel == "realtime":
        text = "Show all my documents"
    if channel != "text":
        consent = f"{base}/voice/consent"
        notice = client.get(consent, headers=headers).json()["notice_id"]
        client.put(consent, headers=headers, json={"notice_id": notice, "granted": True})
    if channel == "voice":
        payload = json.dumps({"transcript": text, "confidence": 0.96, "language": "en"}).encode()
        response = client.post(
            f"{path}/voice",
            headers=headers,
            json={
                "audio_base64": base64.b64encode(payload).decode(),
                "mime_type": "application/json",
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        msg = body["turn"]["assistant_message"]
        audio = json.loads(base64.b64decode(body["assistant_audio"]["audio_base64"]))
        assert audio["text"] == msg["content"]
    else:
        response = client.post(
            f"{path}/messages",
            headers=headers,
            json={"content": text, "channel": "voice" if channel == "realtime" else "text"},
        )
        assert response.status_code == 201, response.text
        msg = response.json()["assistant_message"]
    assert not msg["action_proposal"]
    assert "600 rupees" in msg["content"] and "A-204" in msg["content"]
    assert str(world["hidden"].id) not in json.dumps(msg)
    history = client.get(f"{path}/messages", headers=headers).json()
    assert history[-1]["tool_results_json"] == msg["tool_results_json"]
    trace = db_session.scalar(select(AgentTurnTrace))
    assert trace.channel == ("text" if channel == "text" else "voice")
    assert trace.tool_count == 4 and trace.failed_tool_count == 0
    assert all(tool["elapsed_ms"] >= 0 for tool in trace.tools_json)
    assert {tool["section"] for tool in trace.tools_json} == {1, 2, 3, 4}
    assert "Atorvastatin" not in str(trace.tools_json)
    results = {t["tool"]: t["result"] for t in msg["tool_results_json"] if t["success"]}
    expected = [
        ("lab", "get_released_lab_results", "orders", "order_id", ["Lipid Profile", "LDL", "138"]),
        (
            "prescription",
            "get_my_prescriptions",
            "prescriptions",
            "prescription_id",
            ["Atorvastatin", "10 mg"],
        ),
        ("invoice", "get_my_invoices", "invoices", "invoice_id", ["INR 1,000", "INR 600"]),
        (
            "appointment",
            "get_patient_appointments",
            "appointments",
            "appointment_id",
            ["Dr. Ananya Rao", "A-204", "2nd Floor"],
        ),
    ]
    for kind, tool, key, field, facts in expected:
        doc_id = results[tool][key][0][field]
        url = f"{URL}/{kind}/{doc_id}.pdf"
        pdf = client.get(url, headers=headers)
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
        assert "no-store" in pdf.headers["cache-control"]
        assert doc_id[:8] in pdf.headers["content-disposition"]
        reader = PdfReader(BytesIO(pdf.content), strict=True)
        extracted = " ".join(page.extract_text() for page in reader.pages)
        assert all(fact in extracted for fact in ["ASHA", "asha Test", *facts]), extracted
        assert client.get(url, headers=_h(world["u2"])).status_code == 404
        assert client.get(url, headers=_h(world["staff"])).status_code == 403
        assert client.get(url).status_code == 401
