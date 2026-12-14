import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class VerificationStatus(str, enum.Enum):
    """Staff verification state for patient registration."""

    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class Registration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Patient pre-registration intake and staff verification record."""

    __tablename__ = "registrations"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    submitted_info: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        make_enum(VerificationStatus, name="registration_verification_status_enum"),
        default=VerificationStatus.PENDING,
        index=True,
        nullable=False,
    )
    verified_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    patient = relationship("Patient", back_populates="registrations")
    journey = relationship("PatientJourney", back_populates="registrations")
    verified_by_staff = relationship("User")
