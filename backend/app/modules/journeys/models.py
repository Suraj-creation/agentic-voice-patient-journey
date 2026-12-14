import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, make_enum, utc_now


class JourneyStage(str, enum.Enum):
    """Canonical 7-stage patient journey state machine."""

    ENQUIRY = "ENQUIRY"
    APPOINTMENT = "APPOINTMENT"
    REGISTRATION = "REGISTRATION"
    VISIT = "VISIT"
    DISCHARGE = "DISCHARGE"
    FOLLOW_UP = "FOLLOW_UP"
    COMPLETED = "COMPLETED"


class JourneyStatus(str, enum.Enum):
    """Operational lifecycle status of a patient journey."""

    ACTIVE = "active"
    INTERRUPTED = "interrupted"
    ON_HOLD = "on_hold"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class JourneyTriggerSource(str, enum.Enum):
    """Actor/system origin recorded in the persistent audit trail."""

    PATIENT_ACTION = "patient_action"
    STAFF_ACTION = "staff_action"
    STAFF_OVERRIDE = "staff_override"
    SYSTEM = "system"


class PatientJourney(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks an episode of care for a patient across the 7 journey stages."""

    __tablename__ = "patient_journeys"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    current_stage: Mapped[JourneyStage] = mapped_column(
        make_enum(JourneyStage, name="journey_stage_enum"),
        default=JourneyStage.ENQUIRY,
        index=True,
        nullable=False,
    )
    status: Mapped[JourneyStatus] = mapped_column(
        make_enum(JourneyStatus, name="journey_status_enum"),
        default=JourneyStatus.ACTIVE,
        index=True,
        nullable=False,
    )
    preferred_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    interruption_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient", back_populates="journeys")
    appointments = relationship("Appointment", back_populates="journey")
    registrations = relationship("Registration", back_populates="journey")
    visits = relationship("Visit", back_populates="journey")
    events = relationship(
        "JourneyEvent",
        back_populates="journey",
        cascade="all, delete-orphan",
        order_by="JourneyEvent.created_at.asc()",
    )


class JourneyEvent(UUIDPrimaryKeyMixin, Base):
    """Immutable append-only audit log of journey transitions, interruptions, and actions."""

    __tablename__ = "journey_events"

    journey_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patient_journeys.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    from_stage: Mapped[JourneyStage | None] = mapped_column(
        make_enum(JourneyStage, name="journey_event_from_stage_enum"),
        nullable=True,
    )
    to_stage: Mapped[JourneyStage] = mapped_column(
        make_enum(JourneyStage, name="journey_event_to_stage_enum"),
        index=True,
        nullable=False,
    )
    from_status: Mapped[JourneyStatus | None] = mapped_column(
        make_enum(JourneyStatus, name="journey_event_from_status_enum"),
        nullable=True,
    )
    to_status: Mapped[JourneyStatus] = mapped_column(
        make_enum(JourneyStatus, name="journey_event_to_status_enum"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    trigger_source: Mapped[JourneyTriggerSource] = mapped_column(
        make_enum(JourneyTriggerSource, name="journey_trigger_source_enum"),
        nullable=False,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    journey = relationship("PatientJourney", back_populates="events")
