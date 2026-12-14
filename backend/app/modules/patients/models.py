import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Patient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Synthetic patient demographic and contact profile (FHIR Patient aligned)."""

    __tablename__ = "patients"

    patient_code: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        unique=True,
        index=True,
        nullable=True,
    )
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)

    user = relationship("User", back_populates="patient_profile")
    journeys = relationship(
        "PatientJourney", back_populates="patient", cascade="all, delete-orphan"
    )
    appointments = relationship(
        "Appointment", back_populates="patient", cascade="all, delete-orphan"
    )
    registrations = relationship(
        "Registration", back_populates="patient", cascade="all, delete-orphan"
    )
    visits = relationship("Visit", back_populates="patient", cascade="all, delete-orphan")
    follow_ups = relationship(
        "FollowUp", back_populates="patient", cascade="all, delete-orphan"
    )
    notifications = relationship(
        "Notification", back_populates="patient", cascade="all, delete-orphan"
    )
