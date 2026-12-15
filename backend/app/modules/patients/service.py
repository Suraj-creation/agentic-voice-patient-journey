import secrets
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_ROLES
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.modules.auth.models import User, UserRole
from app.modules.patients.models import Patient
from app.modules.patients.schemas import PatientCreate, PatientUpdate


def _generate_patient_code() -> str:
    return f"PAT-{secrets.token_hex(4).upper()}"


class PatientService:
    """Domain service for synthetic patient profile management and strict access control."""

    @staticmethod
    def get_for_user(db: Session, *, user_id: UUID) -> Patient:
        patient = db.scalar(select(Patient).where(Patient.user_id == user_id))
        if patient is None:
            raise NotFoundError("Patient profile not found for the authenticated user.")
        return patient

    @staticmethod
    def resolve_patient_for_actor(
        db: Session, *, actor: User, requested_patient_id: UUID | None = None
    ) -> Patient:
        """Resolve target patient while never trusting patient_id from patient callers."""
        if actor.role == UserRole.PATIENT:
            own_patient = PatientService.get_for_user(db, user_id=actor.id)
            if requested_patient_id is not None and requested_patient_id != own_patient.id:
                raise ForbiddenError("You do not have permission to access another patient.")
            return own_patient

        if actor.role not in STAFF_ROLES:
            raise ForbiddenError("Insufficient permissions.")
        if requested_patient_id is None:
            raise NotFoundError("patient_id is required for staff operations.")
        patient = db.get(Patient, requested_patient_id)
        if patient is None:
            raise NotFoundError("Patient profile not found.")
        return patient

    @staticmethod
    def create_profile(db: Session, *, actor: User, payload: PatientCreate) -> Patient:
        if actor.role == UserRole.PATIENT:
            existing = db.scalar(select(Patient).where(Patient.user_id == actor.id))
            if existing is not None:
                # Sign-up creates a minimal profile; posting the full profile completes it.
                for field in (
                    "first_name",
                    "last_name",
                    "date_of_birth",
                    "phone",
                    "email",
                    "preferred_language",
                    "address",
                ):
                    value = getattr(payload, field)
                    if value is not None:
                        setattr(existing, field, value.strip() if isinstance(value, str) else value)
                db.commit()
                db.refresh(existing)
                return existing
            linked_user_id: UUID | None = actor.id
            default_email = payload.email or actor.email
        elif actor.role in STAFF_ROLES:
            linked_user_id = payload.user_id
            if linked_user_id is not None:
                user = db.get(User, linked_user_id)
                if user is None:
                    raise NotFoundError("Linked user account not found.")
                existing_link = db.scalar(select(Patient).where(Patient.user_id == linked_user_id))
                if existing_link is not None:
                    raise ConflictError("That user account already has a patient profile.")
            default_email = payload.email
        else:
            raise ForbiddenError("Insufficient permissions.")

        code = (payload.patient_code or _generate_patient_code()).strip().upper()
        if db.scalar(select(Patient).where(Patient.patient_code == code)) is not None:
            raise ConflictError("Patient code already exists.")

        patient = Patient(
            patient_code=code,
            user_id=linked_user_id,
            first_name=payload.first_name.strip(),
            last_name=payload.last_name.strip(),
            date_of_birth=payload.date_of_birth,
            phone=payload.phone,
            email=default_email,
            preferred_language=payload.preferred_language.lower(),
            address=payload.address,
        )
        db.add(patient)
        db.commit()
        db.refresh(patient)
        return patient

    @staticmethod
    def get_by_id_for_actor(db: Session, *, patient_id: UUID, actor: User) -> Patient:
        return PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=patient_id
        )

    @staticmethod
    def update_for_actor(
        db: Session, *, patient_id: UUID | None, actor: User, payload: PatientUpdate
    ) -> Patient:
        patient = PatientService.resolve_patient_for_actor(
            db, actor=actor, requested_patient_id=patient_id
        )
        updates = payload.model_dump(exclude_unset=True)
        for field, value in updates.items():
            if field == "preferred_language" and value is not None:
                value = value.lower()
            setattr(patient, field, value)
        db.commit()
        db.refresh(patient)
        return patient

    @staticmethod
    def search_patients(db: Session, *, query: str | None = None) -> list[Patient]:
        stmt = select(Patient)
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            stmt = stmt.where(
                or_(
                    Patient.patient_code.ilike(pattern),
                    Patient.first_name.ilike(pattern),
                    Patient.last_name.ilike(pattern),
                    Patient.email.ilike(pattern),
                    Patient.phone.ilike(pattern),
                )
            )
        return list(db.scalars(stmt.order_by(Patient.created_at.desc())).all())
