from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import STAFF_LOGIN_ROLES
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.auth.models import User, UserRole
from app.modules.auth.schemas import PatientRegisterRequest, TokenResponse, UserRead
from app.modules.patients.models import Patient
from app.modules.patients.service import _generate_patient_code


class AuthService:
    """Authentication and role-aware login service."""

    @staticmethod
    def _issue_token(user: User) -> TokenResponse:
        token = create_access_token(user_id=user.id, role=user.role.value)
        return TokenResponse(
            access_token=token,
            user=UserRead.model_validate(user),
        )

    @staticmethod
    def register_patient(db: Session, *, payload: PatientRegisterRequest) -> TokenResponse:
        normalized_email = payload.email.lower().strip()
        existing = db.scalar(select(User).where(User.email == normalized_email))
        if existing is not None:
            raise ConflictError("An account with this email already exists.")

        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            role=UserRole.PATIENT,
            is_active=True,
        )
        db.add(user)
        db.flush()
        # A patient account is unusable without its profile (assistant, booking, journey),
        # so create the minimal profile in the same transaction. The patient completes it later.
        first, _, last = user.full_name.partition(" ")
        db.add(
            Patient(
                patient_code=_generate_patient_code(),
                user_id=user.id,
                first_name=first,
                last_name=last.strip() or "-",
                email=normalized_email,
            )
        )
        db.commit()
        db.refresh(user)
        return AuthService._issue_token(user)

    @staticmethod
    def authenticate(
        db: Session,
        *,
        email: str,
        password: str,
        staff_only: bool = False,
    ) -> TokenResponse:
        normalized_email = email.lower().strip()
        user = db.scalar(select(User).where(User.email == normalized_email))
        if user is None or not verify_password(password, user.password_hash):
            raise UnauthorizedError("Invalid email or password.")
        if not user.is_active:
            raise UnauthorizedError("This account has been deactivated.")
        if staff_only and user.role not in STAFF_LOGIN_ROLES:
            raise ForbiddenError("Staff privileges are required for this login endpoint.")
        return AuthService._issue_token(user)
