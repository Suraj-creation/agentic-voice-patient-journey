import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum, utc_now
from app.modules.discharge.models import Discharge, DischargeApprovalStatus  # noqa: F401
from app.modules.queue.models import QueueEntry, QueueStatus  # noqa: F401


class VisitStatus(str, enum.Enum):
    """Hospital visit status (FHIR Encounter aligned)."""

    CHECKED_IN = "checked_in"
    WAITING = "waiting"
    IN_CONSULTATION = "in_consultation"
    DISCHARGED = "discharged"
    CANCELLED = "cancelled"


class Visit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Hospital visit / encounter entity (FHIR Encounter aligned)."""

    __tablename__ = "visits"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="SET NULL"),
        unique=True,
        index=True,
        nullable=True,
    )
    journey_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctors.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    check_in_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )
    status: Mapped[VisitStatus] = mapped_column(
        make_enum(VisitStatus, name="visit_status_enum"),
        default=VisitStatus.CHECKED_IN,
        index=True,
        nullable=False,
    )

    patient = relationship("Patient", back_populates="visits")
    appointment = relationship("Appointment", back_populates="visit")
    journey = relationship("PatientJourney", back_populates="visits")
    doctor = relationship("Doctor", back_populates="visits")
    queue_entry = relationship(
        "QueueEntry", back_populates="visit", uselist=False, cascade="all, delete-orphan"
    )
    discharge = relationship(
        "Discharge", back_populates="visit", uselist=False, cascade="all, delete-orphan"
    )
    follow_ups = relationship(
        "FollowUp", back_populates="visit", cascade="all, delete-orphan"
    )
