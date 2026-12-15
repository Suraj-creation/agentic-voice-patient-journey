from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.auth.models import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)

STAFF_ROLES: tuple[UserRole, ...] = (
    UserRole.RECEPTIONIST,
    UserRole.NURSE,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)

# Service staff (phase 11) may log in to the staff portal but are deliberately NOT in
# STAFF_ROLES, which gates broad patient/appointment/journey access.
SERVICE_STAFF_ROLES: tuple[UserRole, ...] = (
    UserRole.PHARMACIST,
    UserRole.LAB_TECHNICIAN,
    UserRole.BILLING,
)

STAFF_LOGIN_ROLES: tuple[UserRole, ...] = STAFF_ROLES + SERVICE_STAFF_ROLES

CLINICAL_ROLES: tuple[UserRole, ...] = (
    UserRole.NURSE,
    UserRole.DOCTOR,
    UserRole.ADMIN,
)

DISCHARGE_APPROVAL_ROLES: tuple[UserRole, ...] = (
    UserRole.DOCTOR,
    UserRole.ADMIN,
)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Authenticate bearer JWT and return the active User entity."""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Authentication credentials were not provided.")

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise UnauthorizedError("Invalid subject claim in token.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is inactive or does not exist.")
    return user


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    """Build a FastAPI dependency enforcing role-based access control."""

    def _guard(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError("You do not have permission to perform this action.")
        return current_user

    return _guard
