import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class NotificationType(str, enum.Enum):
    """Category of patient notification."""

    APPOINTMENT_CONFIRMATION = "appointment_confirmation"
    APPOINTMENT_REMINDER = "appointment_reminder"
    REGISTRATION_UPDATE = "registration_update"
    QUEUE_UPDATE = "queue_update"
    DISCHARGE_SUMMARY = "discharge_summary"
    FOLLOW_UP_REMINDER = "follow_up_reminder"
    GENERAL = "general"


class DeliveryStatus(str, enum.Enum):
    """Delivery state for scheduled notifications."""

    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Notification(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Scheduled patient notification / reminder (synthetic delivery)."""

    __tablename__ = "notifications"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    follow_up_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("follow_ups.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    notification_type: Mapped[NotificationType] = mapped_column(
        make_enum(NotificationType, name="notification_type_enum", length=32),
        index=True,
        nullable=False,
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    delivery_status: Mapped[DeliveryStatus] = mapped_column(
        make_enum(DeliveryStatus, name="notification_delivery_status_enum"),
        default=DeliveryStatus.PENDING,
        index=True,
        nullable=False,
    )
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    patient = relationship("Patient", back_populates="notifications")
    follow_up = relationship("FollowUp", back_populates="notifications")
