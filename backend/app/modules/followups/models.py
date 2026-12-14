import enum
import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum
from app.modules.notifications.models import (  # noqa: F401
    DeliveryStatus,
    Notification,
    NotificationType,
)


class FollowUpStatus(str, enum.Enum):
    """Post-visit follow-up status."""

    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    MISSED = "missed"
    CANCELLED = "cancelled"


class FollowUp(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled post-visit follow-up record."""

    __tablename__ = "follow_ups"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    scheduled_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    status: Mapped[FollowUpStatus] = mapped_column(
        make_enum(FollowUpStatus, name="follow_up_status_enum"),
        default=FollowUpStatus.SCHEDULED,
        index=True,
        nullable=False,
    )
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    patient = relationship("Patient", back_populates="follow_ups")
    visit = relationship("Visit", back_populates="follow_ups")
    notifications = relationship("Notification", back_populates="follow_up")
