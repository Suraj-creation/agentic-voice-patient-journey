from datetime import date, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.base import utc_now
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice
from app.modules.care.models import CareQueue, CareTask, CareTaskStatus
from app.modules.care.service import CareService
from app.modules.departments.models import Department
from app.modules.doctors.models import Doctor
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.notifications.models import Notification
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription, PrescriptionStatus

API = "/api/v1"
INTERNAL = "INTERNAL-ONLY staff note"
PASSWORD_HASH = hash_password("StaffPass123!")  # argon2 is slow: hash once per module


def _user(db: Session, email: str, role: UserRole, name: str | None = None) -> User:
    user = User(
        email=email,
        password_hash=PASSWORD_HASH,
        full_name=name or email.split("@")[0],
        role=role,
    )
    db.add(user)
    db.flush()
    return user


def _h(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user_id=user.id, role=user.role.value)}"}


class World:
    """Two patients, two doctors, one user per staff role."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.admin = _user(db, "admin@h.example.com", UserRole.ADMIN)
        self.recep = _user(db, "recep@h.example.com", UserRole.RECEPTIONIST)
        self.nurse = _user(db, "nurse@h.example.com", UserRole.NURSE)
        self.pharm = _user(db, "pharm@h.example.com", UserRole.PHARMACIST)
        self.lab = _user(db, "lab@h.example.com", UserRole.LAB_TECHNICIAN)
        self.bill = _user(db, "bill@h.example.com", UserRole.BILLING)
        self.doc_u1 = _user(db, "doc1@h.example.com", UserRole.DOCTOR, "Dr One")
        self.doc_u2 = _user(db, "doc2@h.example.com", UserRole.DOCTOR, "Dr Two")
        dept = Department(code="GEN", name="General Medicine")
        db.add(dept)
        db.flush()
        self.doc1 = Doctor(
            doctor_code="D1",
            user_id=self.doc_u1.id,
            department_id=dept.id,
            full_name="Dr One",
            specialisation="General Medicine",
        )
        self.doc2 = Doctor(
            doctor_code="D2",
            user_id=self.doc_u2.id,
            department_id=dept.id,
            full_name="Dr Two",
            specialisation="General Medicine",
        )
        db.add_all([self.doc1, self.doc2])
        self.pat_u1 = _user(db, "p1@h.example.com", UserRole.PATIENT, "Asha Rao")
        self.pat_u2 = _user(db, "p2@h.example.com", UserRole.PATIENT, "Ben Das")
        self.pat1 = Patient(
            patient_code="P1", user_id=self.pat_u1.id, first_name="Asha", last_name="Rao"
        )
        self.pat2 = Patient(
            patient_code="P2", user_id=self.pat_u2.id, first_name="Ben", last_name="Das"
        )
        db.add_all([self.pat1, self.pat2])
        db.commit()

    def lab_order(self, patient: Patient, *, release: bool) -> LabOrder:
        order = LabOrder(
            patient_id=patient.id,
            ordering_doctor_id=self.doc1.id,
            test_name="Lipid Profile",
            status=LabOrderStatus.RELEASED if release else LabOrderStatus.RESULTED,
            note="staff only lab note",
        )
        order.results.append(
            LabResult(
                analyte="LDL",
                value="138",
                unit="mg/dL",
                reference_range="< 100",
                flag="high",
                released_at=utc_now() if release else None,
            )
        )
        self.db.add(order)
        self.db.commit()
        return order

    def invoice(self, patient: Patient, total: int = 1000, insured: int = 400) -> Invoice:
        inv = Invoice(
            patient_id=patient.id,
            items=[{"description": "Consult", "amount": total}],
            total=total,
            insurance_covered=insured,
            patient_due=total - insured,
            due_date=date.today() + timedelta(days=7),
            note="staff only billing note",
        )
        self.db.add(inv)
        self.db.commit()
        return inv

    def prescription(self, patient: Patient) -> Prescription:
        rx = Prescription(
            patient_id=patient.id,
            doctor_id=self.doc1.id,
            status=PrescriptionStatus.DISPENSED,
            items=[{"drug": "Atorvastatin", "strength": "10 mg", "quantity": 30}],
        )
        self.db.add(rx)
        self.db.commit()
        return rx


@pytest.fixture()
def w(db_session: Session) -> World:
    return World(db_session)


def _consult(client: TestClient, w: World, mode: str, doctor: Doctor | None = None):
    return client.post(
        f"{API}/care/tasks",
        headers=_h(w.pat_u1),
        json={
            "queue": "doctor",
            "kind": "consult",
            "subject": "Review of reports",
            "message": "Can we talk about my reports?",
            "assigned_doctor_id": str((doctor or w.doc1).id),
            "consult_mode": mode,
        },
    )


def _question(client: TestClient, w: World, doctor: Doctor | None = None) -> dict:
    res = client.post(
        f"{API}/care/tasks",
        headers=_h(w.pat_u1),
        json={
            "kind": "question",
            "subject": "Dose question",
            "message": "Should I take it with food?",
            "assigned_doctor_id": str((doctor or w.doc1).id),
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


# ---- patient isolation ----------------------------------------------------------------------


def test_patient_cannot_read_another_patients_records(client: TestClient, w: World) -> None:
    task = _question(client, w)
    order = w.lab_order(w.pat1, release=True)
    inv = w.invoice(w.pat1)
    rx = w.prescription(w.pat1)
    other = _h(w.pat_u2)

    assert client.get(f"{API}/care/tasks/{task['id']}", headers=other).status_code == 404
    assert client.post(f"{API}/care/tasks/{task['id']}/cancel", headers=other).status_code == 404
    assert (
        client.post(
            f"{API}/care/tasks/{task['id']}/messages", headers=other, json={"body": "hi"}
        ).status_code
        == 404
    )
    assert client.get(f"{API}/care/tasks/mine", headers=other).json() == []
    assert client.get(f"{API}/lab/orders/mine", headers=other).json() == []
    assert client.get(f"{API}/billing/invoices/mine", headers=other).json() == []
    assert client.get(f"{API}/prescriptions/mine", headers=other).json() == []
    assert client.post(f"{API}/prescriptions/{rx.id}/refill", headers=other).status_code == 404

    mine = client.get(f"{API}/lab/orders/mine", headers=_h(w.pat_u1)).json()
    assert [o["id"] for o in mine] == [str(order.id)]
    assert [
        i["id"] for i in client.get(f"{API}/billing/invoices/mine", headers=_h(w.pat_u1)).json()
    ] == [str(inv.id)]


def test_patient_cannot_use_staff_endpoints_or_other_patient_id(
    client: TestClient, w: World
) -> None:
    h = _h(w.pat_u1)
    assert client.get(f"{API}/care/inbox", headers=h).status_code == 403
    assert client.get(f"{API}/lab/orders", headers=h).status_code == 403
    assert client.get(f"{API}/prescriptions", headers=h).status_code == 403
    assert client.get(f"{API}/billing/invoices", headers=h).status_code == 403
    # service level: a patient actor can never name another patient
    with pytest.raises(Exception) as exc:
        CareService.list_for_patient(w.db, actor=w.pat_u1, patient_id=w.pat2.id)
    assert "permission" in str(exc.value).lower()


# ---- internal messages ----------------------------------------------------------------------


def test_internal_messages_never_reach_patient_views(client: TestClient, w: World) -> None:
    task = _question(client, w)
    tid = task["id"]
    staff = _h(w.doc_u1)
    r = client.post(
        f"{API}/care/tasks/{tid}/messages",
        headers=staff,
        json={"body": INTERNAL, "visibility": "internal"},
    )
    assert r.status_code == 201
    r = client.post(
        f"{API}/care/tasks/{tid}/messages",
        headers=staff,
        json={"body": "Take it after meals.", "visibility": "patient"},
    )
    assert r.status_code == 201

    patient = _h(w.pat_u1)
    for res in (
        client.get(f"{API}/care/tasks/{tid}", headers=patient),
        client.get(f"{API}/care/tasks/mine", headers=patient),
        client.get(f"{API}/care/unread", headers=patient),
    ):
        assert res.status_code == 200
        assert INTERNAL not in res.text
        assert "Take it after meals." in res.text
        assert '"visibility"' not in res.text
    # the assistant-facing service functions are patient-safe too
    views = CareService.list_for_patient(w.db, actor=w.pat_u1)
    assert INTERNAL not in " ".join(m.body for v in views for m in v.messages)
    assert INTERNAL not in " ".join(
        m.body for m in CareService.unread_for_patient(w.db, actor=w.pat_u1)
    )
    # staff do see it
    detail = client.get(f"{API}/care/tasks/{tid}", headers=staff).json()
    assert any(m["body"] == INTERNAL and m["visibility"] == "internal" for m in detail["messages"])


# ---- lab ------------------------------------------------------------------------------------


def test_unreleased_lab_results_are_hidden_until_release(client: TestClient, w: World) -> None:
    order = w.lab_order(w.pat1, release=False)
    patient = _h(w.pat_u1)
    assert client.get(f"{API}/lab/orders/mine", headers=patient).json() == []
    from app.modules.lab.service import LabService

    assert LabService.released_for_patient(w.db, actor=w.pat_u1) == []

    doc2 = client.post(f"{API}/lab/orders/{order.id}/release", headers=_h(w.doc_u2))
    assert doc2.status_code == 403  # not the ordering doctor
    rel = client.post(f"{API}/lab/orders/{order.id}/release", headers=_h(w.lab))
    assert rel.status_code == 200
    got = client.get(f"{API}/lab/orders/mine", headers=patient).json()
    assert len(got) == 1
    r = got[0]["results"][0]
    assert (r["value"], r["unit"], r["reference_range"], r["flag"]) == (
        "138",
        "mg/dL",
        "< 100",
        "high",
    )
    assert "staff only lab note" not in client.get(f"{API}/lab/orders/mine", headers=patient).text
    assert w.db.query(Notification).filter_by(patient_id=w.pat1.id).count() == 1


def test_lab_staff_enter_and_release_flow(client: TestClient, w: World) -> None:
    res = client.post(
        f"{API}/lab/orders",
        headers=_h(w.doc_u1),
        json={"patient_id": str(w.pat1.id), "test_name": "HbA1c"},
    )
    assert res.status_code == 201
    oid = res.json()["id"]
    assert client.post(f"{API}/lab/orders/{oid}/release", headers=_h(w.lab)).status_code == 422
    assert (
        client.post(
            f"{API}/lab/orders/{oid}/results",
            headers=_h(w.lab),
            json={"results": [{"analyte": "HbA1c", "value": "5.4", "unit": "%"}]},
        ).status_code
        == 200
    )
    assert client.get(f"{API}/lab/orders/mine", headers=_h(w.pat_u1)).json() == []
    # another doctor cannot touch the order; the ordering doctor can release
    other = client.post(f"{API}/lab/orders/{oid}/release", headers=_h(w.doc_u2))
    assert other.status_code == 403
    assert client.post(f"{API}/lab/orders/{oid}/release", headers=_h(w.doc_u1)).status_code == 200
    assert len(client.get(f"{API}/lab/orders/mine", headers=_h(w.pat_u1)).json()) == 1


# ---- queue scoping --------------------------------------------------------------------------


def test_queue_scoping_per_role(client: TestClient, w: World) -> None:
    rx = w.prescription(w.pat1)
    inv = w.invoice(w.pat1)
    patient = _h(w.pat_u1)
    t_doc1 = _question(client, w, w.doc1)
    t_doc2 = _question(client, w, w.doc2)
    refill = client.post(f"{API}/prescriptions/{rx.id}/refill", headers=patient).json()
    bill = client.post(
        f"{API}/care/tasks",
        headers=patient,
        json={
            "kind": "billing_query",
            "subject": "Invoice query",
            "message": "Why this amount?",
            "related_id": str(inv.id),
        },
    ).json()
    assert bill["queue"] == "billing"

    def ids(user: User) -> set[str]:
        res = client.get(f"{API}/care/inbox", headers=_h(user))
        assert res.status_code == 200
        return {t["id"] for t in res.json()}

    assert ids(w.pharm) == {refill["id"]}
    assert ids(w.bill) == {bill["id"]}
    assert ids(w.doc_u1) == {t_doc1["id"]}
    assert ids(w.doc_u2) == {t_doc2["id"]}
    assert ids(w.lab) == set()
    assert ids(w.nurse) == set()
    assert ids(w.admin) == {t_doc1["id"], t_doc2["id"], refill["id"], bill["id"]}

    # direct fetch / update / reply are scoped as well
    assert client.get(f"{API}/care/tasks/{bill['id']}", headers=_h(w.pharm)).status_code == 403
    assert client.get(f"{API}/care/tasks/{t_doc2['id']}", headers=_h(w.doc_u1)).status_code == 403
    assert (
        client.patch(
            f"{API}/care/tasks/{t_doc2['id']}", headers=_h(w.doc_u1), json={"status": "in_progress"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/care/tasks/{bill['id']}/messages", headers=_h(w.lab), json={"body": "x"}
        ).status_code
        == 403
    )
    assert client.get(f"{API}/care/tasks/{bill['id']}", headers=_h(w.bill)).status_code == 200
    # explicit queue filter cannot widen access
    res = client.get(f"{API}/care/inbox?queue=billing", headers=_h(w.pharm))
    assert res.json() == []


# ---- consults -------------------------------------------------------------------------------


def test_consult_validates_doctor_and_mode(client: TestClient, w: World) -> None:
    w.doc1.consultation_modes = ["phone"]
    w.doc2.is_active = False
    w.db.commit()

    rejected = _consult(client, w, "video")
    assert rejected.status_code == 422
    assert "video" in rejected.json()["detail"]
    assert _consult(client, w, "phone").status_code == 201
    assert _consult(client, w, "phone", doctor=w.doc2).status_code == 422  # inactive
    no_doctor = client.post(
        f"{API}/care/tasks",
        headers=_h(w.pat_u1),
        json={"kind": "consult", "subject": "Consult", "message": "hi", "consult_mode": "phone"},
    )
    assert no_doctor.status_code == 422
    no_mode = client.post(
        f"{API}/care/tasks",
        headers=_h(w.pat_u1),
        json={
            "kind": "consult",
            "subject": "Consult",
            "message": "hi",
            "assigned_doctor_id": str(w.doc1.id),
        },
    )
    assert no_mode.status_code == 422


def test_ordering_doctor_can_post_results_but_not_other_doctors(
    client: TestClient, w: World
) -> None:
    res = client.post(
        f"{API}/lab/orders",
        headers=_h(w.doc_u1),
        json={"patient_id": str(w.pat1.id), "test_name": "TSH"},
    )
    oid = res.json()["id"]
    body = {"results": [{"analyte": "TSH", "value": "2.1", "unit": "mIU/L"}]}
    assert (
        client.post(f"{API}/lab/orders/{oid}/results", headers=_h(w.doc_u2), json=body).status_code
        == 403
    )
    assert (
        client.post(f"{API}/lab/orders/{oid}/results", headers=_h(w.doc_u1), json=body).status_code
        == 200
    )


def test_create_task_accepts_keyword_fields(w: World) -> None:
    """Agent-facing call style from the Phase 11 contract."""
    view = CareService.create_task(
        w.db,
        actor=w.pat_u1,
        queue="doctor",
        kind="consult",
        subject="Consult",
        message="Please call me.",
        assigned_doctor_id=w.doc1.id,
        consult_mode="phone",
    )
    assert (view.queue.value, view.kind.value, view.consult_mode.value) == (
        "doctor",
        "consult",
        "phone",
    )
    from app.modules.care.service import escalate_overdue

    assert escalate_overdue(w.db, utc_now()) == []


def test_patient_cannot_start_outbound_and_staff_only_outbound(
    client: TestClient, w: World
) -> None:
    body = {"kind": "outbound", "subject": "Hello", "message": "hi"}
    assert client.post(f"{API}/care/tasks", headers=_h(w.pat_u1), json=body).status_code == 403
    staff_question = {
        "kind": "question",
        "subject": "Hello",
        "message": "hi",
        "patient_id": str(w.pat1.id),
    }
    assert (
        client.post(f"{API}/care/tasks", headers=_h(w.nurse), json=staff_question).status_code
        == 403
    )


# ---- escalation -----------------------------------------------------------------------------


def test_escalate_overdue_marks_open_tasks_and_front_desk_sees_them(
    client: TestClient, w: World
) -> None:
    task = _question(client, w)
    fresh = _question(client, w, w.doc2)
    rec = w.db.get(CareTask, UUID(task["id"]))
    assert rec is not None
    assert (rec.escalate_after - rec.created_at).total_seconds() == pytest.approx(4 * 3600, abs=5)
    # a staff reply parks the second task with the patient: it must not escalate
    client.post(
        f"{API}/care/tasks/{fresh['id']}/messages",
        headers=_h(w.doc_u2),
        json={"body": "Please send a photo."},
    )

    assert CareService.escalate_overdue(w.db, utc_now() + timedelta(hours=1)) == []
    done = CareService.escalate_overdue(w.db, utc_now() + timedelta(hours=5))
    assert [t.id for t in done] == [UUID(task["id"])]
    w.db.refresh(rec)
    assert rec.status == CareTaskStatus.ESCALATED
    assert w.db.get(CareTask, UUID(fresh["id"])).status == CareTaskStatus.WAITING_PATIENT
    assert CareService.escalate_overdue(w.db, utc_now() + timedelta(hours=9)) == []  # idempotent

    recep = client.get(f"{API}/care/inbox", headers=_h(w.recep)).json()
    assert [t["id"] for t in recep] == [task["id"]]
    assert client.get(f"{API}/care/tasks/{task['id']}", headers=_h(w.pharm)).status_code == 403
    # the escalation note is internal
    assert INTERNAL not in client.get(f"{API}/care/tasks/{task['id']}", headers=_h(w.pat_u1)).text
    patient_detail = client.get(f"{API}/care/tasks/{task['id']}", headers=_h(w.pat_u1)).json()
    assert all("Auto-escalated" not in m["body"] for m in patient_detail["messages"])


# ---- pharmacy -------------------------------------------------------------------------------


def test_refill_creates_pharmacy_task_and_is_idempotent(client: TestClient, w: World) -> None:
    rx = w.prescription(w.pat1)
    first = client.post(f"{API}/prescriptions/{rx.id}/refill", headers=_h(w.pat_u1))
    assert first.status_code == 201
    body = first.json()
    assert (body["queue"], body["kind"], body["status"]) == ("pharmacy", "refill", "open")
    again = client.post(f"{API}/prescriptions/{rx.id}/refill", headers=_h(w.pat_u1))
    assert again.json()["id"] == body["id"]
    assert w.db.query(CareTask).filter_by(patient_id=w.pat1.id).count() == 1
    inbox = client.get(f"{API}/care/inbox", headers=_h(w.pharm)).json()
    assert [t["id"] for t in inbox] == [body["id"]]


def test_prescription_flow_and_roles(client: TestClient, w: World) -> None:
    create = client.post(
        f"{API}/prescriptions",
        headers=_h(w.doc_u1),
        json={
            "patient_id": str(w.pat1.id),
            "items": [{"drug": "Metformin", "strength": "500 mg", "quantity": 60}],
        },
    )
    assert create.status_code == 201
    rid = create.json()["id"]
    assert (
        client.post(
            f"{API}/prescriptions",
            headers=_h(w.pharm),
            json={"patient_id": str(w.pat1.id), "items": [{"drug": "X"}]},
        ).status_code
        == 403
    )
    # doctors cannot quote or dispense; other doctors cannot touch it
    assert (
        client.patch(
            f"{API}/prescriptions/{rid}", headers=_h(w.doc_u1), json={"quote_total": 5}
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{API}/prescriptions/{rid}", headers=_h(w.doc_u2), json={"status": "cancelled"}
        ).status_code
        == 403
    )
    ready = client.patch(
        f"{API}/prescriptions/{rid}",
        headers=_h(w.pharm),
        json={"status": "ready", "quote_total": 640, "pharmacy_note": "Counter 3"},
    )
    assert ready.status_code == 200
    mine = client.get(f"{API}/prescriptions/mine", headers=_h(w.pat_u1)).json()
    assert (mine[0]["status"], mine[0]["quote_total"]) == ("ready", 640)
    assert "patient_id" not in mine[0]
    assert w.db.query(Notification).filter_by(patient_id=w.pat1.id).count() == 1


# ---- billing --------------------------------------------------------------------------------


def test_payment_recording_updates_invoice_status(client: TestClient, w: World) -> None:
    inv = w.invoice(w.pat1, total=1000, insured=400)  # patient owes 600
    url = f"{API}/billing/invoices/{inv.id}/payments"
    assert (
        client.post(
            url, headers=_h(w.pat_u1), json={"amount": 100, "method": "counter_cash"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            url, headers=_h(w.pharm), json={"amount": 100, "method": "counter_cash"}
        ).status_code
        == 403
    )

    part = client.post(url, headers=_h(w.bill), json={"amount": 250, "method": "upi_at_counter"})
    assert part.status_code == 201
    assert (part.json()["status"], part.json()["patient_due"]) == ("partially_paid", 350)
    assert (
        client.post(
            url, headers=_h(w.bill), json={"amount": 351, "method": "counter_cash"}
        ).status_code
        == 422
    )
    paid = client.post(url, headers=_h(w.bill), json={"amount": 350, "method": "counter_card"})
    assert (paid.json()["status"], paid.json()["patient_due"]) == ("paid", 0)
    assert len(paid.json()["payments"]) == 2
    assert (
        client.post(
            url, headers=_h(w.bill), json={"amount": 1, "method": "counter_cash"}
        ).status_code
        == 422
    )

    mine = client.get(f"{API}/billing/invoices/mine", headers=_h(w.pat_u1)).json()[0]
    assert mine["status"] == "paid" and "note" not in mine and "patient_name" not in mine
    assert "staff only billing note" not in str(mine)


def test_create_invoice_and_insurance_payment(client: TestClient, w: World) -> None:
    res = client.post(
        f"{API}/billing/invoices",
        headers=_h(w.bill),
        json={
            "patient_id": str(w.pat1.id),
            "items": [
                {"description": "Consult", "amount": 800},
                {"description": "Lab", "amount": 200},
            ],
            "insurance_covered": 700,
        },
    )
    assert res.status_code == 201
    inv = res.json()
    assert (inv["total"], inv["patient_due"], inv["status"]) == (1000, 300, "unpaid")
    over = client.post(
        f"{API}/billing/invoices",
        headers=_h(w.bill),
        json={
            "patient_id": str(w.pat1.id),
            "items": [{"description": "x", "amount": 10}],
            "insurance_covered": 11,
        },
    )
    assert over.status_code == 422
    ins = client.post(
        f"{API}/billing/invoices/{inv['id']}/payments",
        headers=_h(w.admin),
        json={"amount": 700, "method": "insurance"},
    )
    assert (ins.json()["status"], ins.json()["patient_due"]) == ("partially_paid", 300)


# ---- outbound messages, unread --------------------------------------------------------------


def test_outbound_message_creates_notification_and_unread(client: TestClient, w: World) -> None:
    res = client.post(
        f"{API}/care/tasks",
        headers=_h(w.doc_u1),
        json={
            "kind": "outbound",
            "patient_id": str(w.pat1.id),
            "subject": "Your blood test reports are ready",
            "message": "Please book a review.",
        },
    )
    assert res.status_code == 201, res.text
    task = res.json()
    assert (task["queue"], task["status"], task["assigned_doctor_id"]) == (
        "doctor",
        "waiting_patient",
        str(w.doc1.id),
    )
    notes = w.db.query(Notification).filter_by(patient_id=w.pat1.id).all()
    assert len(notes) == 1 and "Dr One" in notes[0].message and not notes[0].is_read

    patient = _h(w.pat_u1)
    unread = client.get(f"{API}/care/unread", headers=patient).json()
    assert len(unread) == 1 and unread[0]["task_id"] == task["id"]
    assert unread[0]["author_role"] == "doctor" and unread[0]["body"] == "Please book a review."
    assert client.get(f"{API}/care/unread", headers=_h(w.pat_u2)).json() == []
    assert client.get(f"{API}/care/tasks/mine", headers=patient).json()[0]["unread_count"] == 1

    assert (
        client.post(f"{API}/care/tasks/{task['id']}/read", headers=_h(w.pat_u2)).status_code == 404
    )
    marked = client.post(f"{API}/care/tasks/{task['id']}/read", headers=patient)
    assert marked.json() == {"marked": 1}
    assert client.get(f"{API}/care/unread", headers=patient).json() == []

    # patient reply reopens the thread and starts a fresh escalation clock
    reply = client.post(
        f"{API}/care/tasks/{task['id']}/messages", headers=patient, json={"body": "Booked, thanks."}
    )
    assert reply.status_code == 201 and reply.json()["status"] == "open"
    assert (
        client.get(f"{API}/care/unread", headers=patient).json() == []
    )  # own message isn't unread


def test_staff_patient_visible_reply_notifies_and_parks_task(client: TestClient, w: World) -> None:
    task = _question(client, w)
    client.post(
        f"{API}/care/tasks/{task['id']}/messages",
        headers=_h(w.doc_u1),
        json={"body": "Yes, with food.", "visibility": "patient"},
    )
    assert w.db.query(Notification).filter_by(patient_id=w.pat1.id).count() == 1
    detail = client.get(f"{API}/care/tasks/{task['id']}", headers=_h(w.doc_u1)).json()
    assert detail["status"] == "waiting_patient"
    # internal notes do not notify
    client.post(
        f"{API}/care/tasks/{task['id']}/messages",
        headers=_h(w.doc_u1),
        json={"body": INTERNAL, "visibility": "internal"},
    )
    assert w.db.query(Notification).filter_by(patient_id=w.pat1.id).count() == 1


def test_patient_can_cancel_and_staff_status_flow(client: TestClient, w: World) -> None:
    task = _question(client, w)
    sched = client.patch(
        f"{API}/care/tasks/{task['id']}", headers=_h(w.doc_u1), json={"status": "scheduled"}
    )
    assert sched.status_code == 422  # needs scheduled_at
    ok = client.patch(
        f"{API}/care/tasks/{task['id']}",
        headers=_h(w.doc_u1),
        json={"status": "scheduled", "scheduled_at": (utc_now() + timedelta(days=1)).isoformat()},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"
    cancelled = client.post(f"{API}/care/tasks/{task['id']}/cancel", headers=_h(w.pat_u1))
    assert cancelled.json()["status"] == "cancelled"
    assert (
        client.post(f"{API}/care/tasks/{task['id']}/cancel", headers=_h(w.pat_u1)).status_code
        == 422
    )
    assert (
        client.post(
            f"{API}/care/tasks/{task['id']}/messages", headers=_h(w.pat_u1), json={"body": "hello?"}
        ).status_code
        == 422
    )


# ---- roles ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "email", ["pharm@h.example.com", "lab@h.example.com", "bill@h.example.com"]
)
def test_service_staff_can_log_in_via_staff_login(client: TestClient, w: World, email: str) -> None:
    res = client.post(f"{API}/auth/staff/login", json={"email": email, "password": "StaffPass123!"})
    assert res.status_code == 200, res.text
    assert res.json()["user"]["role"] in {"pharmacist", "lab_technician", "billing"}


def test_service_roles_do_not_gain_broad_staff_access(client: TestClient, w: World) -> None:
    # not in STAFF_ROLES: cannot list another patient's notifications or appointments
    h = _h(w.bill)
    assert client.get(f"{API}/notifications?patient_id={w.pat1.id}", headers=h).status_code == 403


def test_inbox_queue_filter_for_admin(client: TestClient, w: World) -> None:
    _question(client, w)
    res = client.get(f"{API}/care/inbox?queue=doctor&status=open", headers=_h(w.admin))
    assert len(res.json()) == 1
    assert client.get(f"{API}/care/inbox?queue=lab", headers=_h(w.admin)).json() == []
    assert CareQueue.DOCTOR.value == "doctor"
