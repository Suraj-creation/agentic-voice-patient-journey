import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class AppointmentStatus(str, enum.Enum):
    """Appointment booking lifecycle status (FHIR Appointment aligned)."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    CHECKED_IN = "checked_in"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class Appointment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled patient appointment with double-booking prevention at DB level."""

    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="ck_appointments_duration_pos"),
        Index(
            "uq_appointments_active_doctor_slot",
            "doctor_id",
            "scheduled_at",
            unique=True,
            postgresql_where=text("status != 'cancelled'"),
            sqlite_where=text("status != 'cancelled'"),
        ),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("doctors.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    status: Mapped[AppointmentStatus] = mapped_column(
        make_enum(AppointmentStatus, name="appointment_status_enum"),
        default=AppointmentStatus.CONFIRMED,
        index=True,
        nullable=False,
    )
    reason_for_visit: Mapped[str | None] = mapped_column(String(500), nullable=True)

    patient = relationship("Patient", back_populates="appointments")
    doctor = relationship("Doctor", back_populates="appointments")
    journey = relationship("PatientJourney", back_populates="appointments")
    visit = relationship("Visit", back_populates="appointment", uselist=False)
