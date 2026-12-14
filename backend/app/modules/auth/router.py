from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    LoginRequest,
    PatientRegisterRequest,
    TokenResponse,
    UserRead,
)
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new patient user account",
)
def register_patient(
    payload: PatientRegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    return AuthService.register_patient(db, payload=payload)


@router.post("/login", response_model=TokenResponse, summary="User login (patient or staff)")
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    return AuthService.authenticate(db, email=payload.email, password=payload.password)


@router.post("/staff/login", response_model=TokenResponse, summary="Staff-only login")
def staff_login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    return AuthService.authenticate(
        db, email=payload.email, password=payload.password, staff_only=True
    )


@router.get("/me", response_model=UserRead, summary="Get authenticated user profile")
def get_me(current_user: Annotated[User, Depends(get_current_user)]) -> UserRead:
    return UserRead.model_validate(current_user)
