"""Create the dedicated synthetic patient and reports for the hosted demonstration."""

import secrets
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.models_registry  # noqa: F401
from app.core.config import get_settings
from app.core.hospital_time import to_hospital
from app.core.security import hash_password
from app.db.base import utc_now
from app.db.session import SessionLocal
from app.modules.auth.models import User, UserRole
from app.modules.discharge.models import Discharge, DischargeApprovalStatus
from app.modules.doctors.models import Doctor
from app.modules.followups.models import FollowUp
from app.modules.lab.models import LabOrder, LabOrderStatus, LabResult
from app.modules.patients.models import Patient
from app.modules.registrations.models import Registration, VerificationStatus
from app.modules.visits.models import Visit, VisitStatus
from app.scripts.seed_care import SEED_DOCTOR_CODE, SEED_NOTE, _seed_patient

DEMO_EMAIL = "demo.patient@purposive.example.com"
_CREDENTIALS = Path(__file__).resolve().parents[2] / "vercel_demo_patient.local.txt"
_REPORTS = (
    ("HbA1c", "HbA1c", "5.4", "%"),
    ("Thyroid panel", "TSH", "2.1", "mIU/L"),
    ("Urinalysis", "Specific gravity", "1.015", None),
)


def seed_demo(db: Session, *, email: str, credentials_path: Path) -> Patient:
    doctor = db.scalar(select(Doctor).where(Doctor.doctor_code == SEED_DOCTOR_CODE))
    lab_user = db.scalar(select(User).where(User.role == UserRole.LAB_TECHNICIAN).limit(1))
    admin = db.scalar(select(User).where(User.role == UserRole.ADMIN).limit(1))
    if doctor is None or lab_user is None or admin is None:
        raise RuntimeError(
            "Seed the hospital directory and staff before creating the demo patient."
        )

    user = db.scalar(select(User).where(User.email == email))
    password = None
    if user is None:
        if credentials_path.exists():
            raise RuntimeError("Use a separate credential file for this database.")
        password = secrets.token_urlsafe(20)
        user = User(
            email=email,
            full_name="Meera Demo",
            password_hash=hash_password(password),
            role=UserRole.PATIENT,
        )
        db.add(user)
        db.flush()

    patient = db.scalar(select(Patient).where(Patient.user_id == user.id))
    if patient is None:
        if password is None:
            raise RuntimeError(
                "The requested email already belongs to an account without a demo profile."
            )
        patient = Patient(
            patient_code="PURPOSIVE-DEMO",
            user_id=user.id,
            first_name="Meera",
            last_name="Demo",
            email=email,
            preferred_language="en",
        )
        db.add(patient)
        db.flush()
    if user.role != UserRole.PATIENT or patient.patient_code != "PURPOSIVE-DEMO":
        raise RuntimeError("Refusing to add synthetic records to an existing patient.")

    _seed_patient(db, patient, doctor, lab_user)
    db.flush()
    now = utc_now()
    existing = set(db.scalars(select(LabOrder.test_name).where(LabOrder.patient_id == patient.id)))
    for index, (name, analyte, value, unit) in enumerate(_REPORTS, start=1):
        if name not in existing:
            db.add(
                LabOrder(
                    patient_id=patient.id,
                    ordering_doctor_id=doctor.id,
                    created_by_user_id=lab_user.id,
                    test_name=name,
                    status=LabOrderStatus.RELEASED,
                    note=SEED_NOTE,
                    results=[
                        LabResult(
                            analyte=analyte,
                            value=value,
                            unit=unit,
                            released_at=now - timedelta(days=index),
                            released_by_user_id=lab_user.id,
                        )
                    ],
                )
            )
    if "Vitamin D" not in existing:
        db.add(
            LabOrder(
                patient_id=patient.id,
                test_name="Vitamin D",
                ordering_doctor_id=doctor.id,
                created_by_user_id=lab_user.id,
                status=LabOrderStatus.SAMPLE_COLLECTED,
                note=SEED_NOTE,
            )
        )
    if not db.scalar(select(Registration.id).where(Registration.patient_id == patient.id).limit(1)):
        db.add(
            Registration(
                patient_id=patient.id,
                verification_status=VerificationStatus.VERIFIED,
                verified_by_staff_id=admin.id,
                verified_at=now,
                submitted_info={"synthetic_demo": True},
            )
        )
    visit = db.scalar(
        select(Visit)
        .where(Visit.patient_id == patient.id, Visit.status == VisitStatus.DISCHARGED)
        .order_by(Visit.check_in_at.asc())
        .limit(1)
    )
    if visit is not None:
        if db.scalar(select(Discharge.id).where(Discharge.visit_id == visit.id)) is None:
            db.add(
                Discharge(
                    visit_id=visit.id,
                    discharged_at=visit.check_in_at + timedelta(hours=4),
                    approval_status=DischargeApprovalStatus.APPROVED,
                    approved_instructions=(
                        "Synthetic demo discharge summary. Bring the released reports to the "
                        "follow-up visit with General Medicine."
                    ),
                    approved_by_staff_id=admin.id,
                    approved_at=visit.check_in_at + timedelta(hours=4),
                )
            )
        if db.scalar(select(FollowUp.id).where(FollowUp.visit_id == visit.id).limit(1)) is None:
            db.add(
                FollowUp(
                    patient_id=patient.id,
                    visit_id=visit.id,
                    scheduled_date=to_hospital(now).date() + timedelta(days=7),
                    notes="Bring the released reports to the General Medicine review.",
                )
            )
    db.commit()
    if password is not None:
        credentials_path.write_text(f"Email: {email}\nPassword: {password}\n", encoding="utf-8")
    return patient


if __name__ == "__main__":
    with SessionLocal() as session:
        seed_demo(
            session,
            email=get_settings().DEMO_PATIENT_EMAIL or DEMO_EMAIL,
            credentials_path=_CREDENTIALS,
        )
    print(f"Demo patient is ready. Credentials are stored in {_CREDENTIALS.name}.")
