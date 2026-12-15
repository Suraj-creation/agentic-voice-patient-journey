"""Idempotent seed of care-coordination demo data (synthetic, labelled as seed data).

Run after seed_directory: python -m app.scripts.seed_care

Creates a pharmacist, lab technician and billing account (random passwords are appended
ONLY to backend/seed_credentials.local.txt, never printed) and, for every patient account,
one past visit, one lab order with released results, one ready prescription, one unpaid
invoice with an insurance split and one outbound doctor message.
"""

import os
import secrets
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.models_registry  # noqa: F401  (register all mappers)
from app.core.security import hash_password
from app.db.base import utc_now
from app.db.session import SessionLocal
from app.modules.auth.models import User, UserRole
from app.modules.billing.models import Invoice
from app.modules.care.models import CareQueue, CareTask, CareTaskKind
from app.modules.care.service import CareService
from app.modules.doctors.models import Doctor
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.patients.models import Patient
from app.modules.pharmacy.models import Prescription, PrescriptionStatus
from app.modules.visits.models import Visit, VisitStatus

SEED_NOTE = "[seed] synthetic demo data"  # staff-only note fields
# Patient-visible text must read naturally (it is spoken aloud), so it carries no marker.
SEED_RX_NOTE = "Ready for pickup at the pharmacy counter."
CREDENTIALS_FILE = Path(
    os.environ.get("SEED_CREDENTIALS_FILE")
    or Path(__file__).resolve().parents[2] / "seed_credentials.local.txt"
)
SEED_DOCTOR_CODE = "DOC-GENMED-01"
SEED_SUBJECT = "Your blood test reports are ready"

STAFF = [
    ("pharmacist@hospital.example.com", "Pharmacy Counter", UserRole.PHARMACIST),
    ("lab.technician@hospital.example.com", "Laboratory Technician", UserRole.LAB_TECHNICIAN),
    ("billing@hospital.example.com", "Billing Desk", UserRole.BILLING),
]

# (analyte, value, unit, reference range, flag)
LAB_RESULTS = [
    ("Hemoglobin", "13.8", "g/dL", "13.0 - 17.0", "normal"),
    ("White Blood Cell Count", "7.2", "10^3/uL", "4.0 - 11.0", "normal"),
    ("Platelet Count", "238", "10^3/uL", "150 - 410", "normal"),
    ("Total Cholesterol", "214", "mg/dL", "< 200", "high"),
    ("LDL Cholesterol", "138", "mg/dL", "< 100", "high"),
    ("HDL Cholesterol", "46", "mg/dL", "> 40", "normal"),
    ("Triglycerides", "148", "mg/dL", "< 150", "normal"),
]

RX_ITEMS = [
    {
        "drug": "Atorvastatin",
        "strength": "10 mg",
        "form": "tablet",
        "dose": "1 tablet",
        "frequency": "once daily at night",
        "duration": "30 days",
        "quantity": 30,
    },
    {
        "drug": "Cholecalciferol (Vitamin D3)",
        "strength": "60000 IU",
        "form": "capsule",
        "dose": "1 capsule",
        "frequency": "once weekly",
        "duration": "8 weeks",
        "quantity": 8,
    },
    {
        "drug": "Omega-3 fatty acids",
        "strength": "1000 mg",
        "form": "capsule",
        "dose": "1 capsule",
        "frequency": "once daily after food",
        "duration": "30 days",
        "quantity": 30,
    },
]


def _ensure_staff(db: Session) -> tuple[list[str], dict[UserRole, User]]:
    users: dict[UserRole, User] = {}
    lines: list[str] = []
    for email, name, role in STAFF:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            password = secrets.token_urlsafe(12)
            user = User(
                email=email, password_hash=hash_password(password), full_name=name, role=role
            )
            db.add(user)
            db.flush()
            lines.append(f"{email} {password} {role.value}\n")  # same format as seed_staff
        users[role] = user
    return lines, users


def _seed_patient(db: Session, patient: Patient, doctor: Doctor, lab_user: User) -> int:
    """Seed one patient's clinical history. Returns how many records were created."""
    made = 0
    now = utc_now()
    visit = db.scalar(
        select(Visit).where(Visit.patient_id == patient.id, Visit.status == VisitStatus.DISCHARGED)
    )
    if visit is None:
        visit = Visit(
            patient_id=patient.id,
            doctor_id=doctor.id,
            check_in_at=now - timedelta(days=5),
            status=VisitStatus.DISCHARGED,
        )
        db.add(visit)
        db.flush()
        made += 1

    if (
        db.scalar(
            select(LabOrder.id).where(LabOrder.patient_id == patient.id, LabOrder.note == SEED_NOTE)
        )
        is None
    ):
        order = LabOrder(
            patient_id=patient.id,
            ordering_doctor_id=doctor.id,
            test_name="Complete Blood Count + Lipid Profile",
            prep_instructions="Fast for 10 to 12 hours; water is allowed.",
            status=LabOrderStatus.RELEASED,
            scheduled_at=now - timedelta(days=4),
            note=SEED_NOTE,
            created_by_user_id=lab_user.id,
        )
        released = now - timedelta(days=2)
        for i, (analyte, value, unit, rng, flag) in enumerate(LAB_RESULTS):
            order.results.append(
                LabResult(
                    sort_order=i,
                    analyte=analyte,
                    value=value,
                    unit=unit,
                    reference_range=rng,
                    flag=flag,
                    released_at=released,
                    released_by_user_id=lab_user.id,
                )
            )
        db.add(order)
        made += 1

    if (
        db.scalar(
            select(Prescription.id).where(
                Prescription.patient_id == patient.id,
                Prescription.pharmacy_note == SEED_RX_NOTE,
            )
        )
        is None
    ):
        db.add(
            Prescription(
                patient_id=patient.id,
                doctor_id=doctor.id,
                issued_at=now - timedelta(days=3),
                status=PrescriptionStatus.READY,
                items=RX_ITEMS,
                pharmacy_note=SEED_RX_NOTE,
                quote_total=640,
            )
        )
        made += 1

    if (
        db.scalar(
            select(Invoice.id).where(Invoice.patient_id == patient.id, Invoice.note == SEED_NOTE)
        )
        is None
    ):
        db.add(
            Invoice(
                patient_id=patient.id,
                visit_id=visit.id,
                items=[
                    {"description": "General Medicine consultation", "amount": 800},
                    {"description": "Complete Blood Count + Lipid Profile", "amount": 1450},
                ],
                total=2250,
                insurance_covered=1500,
                patient_due=750,
                due_date=date.today() + timedelta(days=7),
                note=SEED_NOTE,
                created_by_user_id=None,
            )
        )
        made += 1

    if (
        db.scalar(
            select(CareTask.id).where(
                CareTask.patient_id == patient.id,
                CareTask.kind == CareTaskKind.OUTBOUND,
                CareTask.subject == SEED_SUBJECT,
            )
        )
        is None
    ):
        CareService.send_outbound(
            db,
            patient_id=patient.id,
            queue=CareQueue.DOCTOR,
            subject=SEED_SUBJECT,
            body=(
                "Your blood test reports are ready. Please book a short review with me "
                "so we can go through them together."
            ),
            author=None,
            author_role="doctor",
            author_name=doctor.full_name,
            assigned_doctor_id=doctor.id,
            commit=False,
        )
        made += 1
    return made


def seed(db: Session) -> dict[str, int]:
    lines, users = _ensure_staff(db)
    db.commit()  # accounts exist before their passwords are written anywhere
    if lines:
        with CREDENTIALS_FILE.open("a", encoding="utf-8") as fh:
            fh.writelines(lines)
    result = {"staff_accounts_created": len(lines), "patients_seeded": 0, "records_created": 0}
    doctor = db.scalar(select(Doctor).where(Doctor.doctor_code == SEED_DOCTOR_CODE))
    if doctor is None:
        print(
            f"Directory seed missing ({SEED_DOCTOR_CODE}); skipped clinical seed. "
            "Run: python -m app.scripts.seed_directory"
        )
        return result
    patients = db.scalars(
        select(Patient).join(User, User.id == Patient.user_id).where(User.role == UserRole.PATIENT)
    ).all()
    for patient in patients:
        made = _seed_patient(db, patient, doctor, users[UserRole.LAB_TECHNICIAN])
        if made:
            result["patients_seeded"] += 1
            result["records_created"] += made
    db.commit()
    return result


if __name__ == "__main__":
    with SessionLocal() as session:
        print(seed(session))
