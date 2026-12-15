"""Idempotent seed of staff logins: admin, receptionist, nurse and one doctor account per
original doctor (linked via doctors.user_id).

Run: python -m app.scripts.seed_staff   (after seed_directory)
Passwords are random and written ONLY to backend/seed_credentials.local.txt. An existing
account is never touched, so its password is never overwritten.
"""

import secrets
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

import app.db.models_registry  # noqa: F401  (register all mappers)
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.modules.auth.models import User, UserRole
from app.modules.doctors.models import Doctor

EMAIL_DOMAIN = "purposive-hospital.example.com"
CREDENTIALS_FILE = Path(__file__).resolve().parents[2] / "seed_credentials.local.txt"

STAFF = [
    ("admin", "Hospital Administrator", UserRole.ADMIN),
    ("reception", "Front Desk Receptionist", UserRole.RECEPTIONIST),
    ("nurse", "Ward Nurse", UserRole.NURSE),
]

# The 9 doctors seeded before the directory was enriched.
ORIGINAL_DOCTOR_CODES = [
    "DOC-CARDIO-01",
    "DOC-CARDIO-02",
    "DOC-GENMED-01",
    "DOC-GENMED-02",
    "DOC-ORTHO-01",
    "DOC-PEDS-01",
    "DOC-PEDS-02",
    "DOC-DERM-01",
    "DOC-NEURO-01",
]


def _doctor_email(full_name: str) -> str:
    return full_name.removeprefix("Dr. ").lower().replace(" ", ".") + f"@{EMAIL_DOMAIN}"


def seed(db: Session, credentials_path: Path | None = None) -> int:
    """Create missing accounts; return how many were created."""
    path = credentials_path or CREDENTIALS_FILE
    lines: list[str] = []

    def ensure(email: str, full_name: str, role: UserRole) -> User | None:
        """Return the user if newly created, else None (existing accounts are left alone)."""
        if db.scalar(select(User).where(User.email == email)) is not None:
            return None
        password = secrets.token_urlsafe(12)
        user = User(
            email=email,
            password_hash=hash_password(password),
            full_name=full_name,
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
        lines.append(f"{email} {password} {role.value}")
        return user

    for local, full_name, role in STAFF:
        ensure(f"{local}@{EMAIL_DOMAIN}", full_name, role)

    for code in ORIGINAL_DOCTOR_CODES:
        doctor = db.scalar(select(Doctor).where(Doctor.doctor_code == code))
        if doctor is None or doctor.user_id is not None:
            continue
        email = _doctor_email(doctor.full_name)
        user = ensure(email, doctor.full_name, UserRole.DOCTOR)
        if user is None:  # account exists already: just link it if it is a free doctor account
            user = db.scalar(select(User).where(User.email == email))
            if user is None or user.role != UserRole.DOCTOR:
                continue
            if db.scalar(select(Doctor.id).where(Doctor.user_id == user.id)) is not None:
                continue
        doctor.user_id = user.id

    db.commit()
    if lines:
        with path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    return len(lines)


if __name__ == "__main__":
    with SessionLocal() as session:
        print(f"wrote {seed(session)} accounts to seed_credentials.local.txt")
