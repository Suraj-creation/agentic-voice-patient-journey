import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum, utc_now


class CareQueue(str, enum.Enum):
    DOCTOR = "doctor"
    NURSING = "nursing"
    PHARMACY = "pharmacy"
    LAB = "lab"
    BILLING = "billing"
    FRONT_DESK = "front_desk"


class CareTaskKind(str, enum.Enum):
    QUESTION = "question"
    CONSULT = "consult"
    CALLBACK = "callback"
    REFILL = "refill"
    REPORT_REQUEST = "report_request"
    BILLING_QUERY = "billing_query"
    OUTBOUND = "outbound"


class CareTaskStatus(str, enum.Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING_PATIENT = "waiting_patient"
    SCHEDULED = "scheduled"
    RESOLVED = "resolved"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    ESCALATED = "escalated"


class CareTaskPriority(str, enum.Enum):
    ROUTINE = "routine"
    SOON = "soon"
    URGENT = "urgent"


class ConsultMode(str, enum.Enum):
    IN_PERSON = "in_person"
    VIDEO = "video"
    PHONE = "phone"


class MessageVisibility(str, enum.Enum):
    PATIENT = "patient"
    INTERNAL = "internal"


class CareTask(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Two-way coordination record between a patient and a staff queue."""

    __tablename__ = "care_tasks"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    queue: Mapped[CareQueue] = mapped_column(
        make_enum(CareQueue, name="care_queue_enum"), index=True, nullable=False
    )
    kind: Mapped[CareTaskKind] = mapped_column(
        make_enum(CareTaskKind, name="care_task_kind_enum"), index=True, nullable=False
    )
    assigned_doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctors.id", ondelete="SET NULL"), index=True, nullable=True
    )
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    consult_mode: Mapped[ConsultMode | None] = mapped_column(
        make_enum(ConsultMode, name="care_consult_mode_enum"), nullable=True
    )
    preferred_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    meeting_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[CareTaskStatus] = mapped_column(
        make_enum(CareTaskStatus, name="care_task_status_enum"),
        default=CareTaskStatus.OPEN,
        index=True,
        nullable=False,
    )
    priority: Mapped[CareTaskPriority] = mapped_column(
        make_enum(CareTaskPriority, name="care_task_priority_enum"),
        default=CareTaskPriority.ROUTINE,
        nullable=False,
    )
    escalate_after: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    # Prescription (refill), lab order (report_request) or invoice (billing_query) id.
    related_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    patient = relationship("Patient")
    assigned_doctor = relationship("Doctor")
    messages = relationship(
        "CareTaskMessage",
        back_populates="task",
        cascade="all, delete-orphan",
        order_by="CareTaskMessage.created_at",
    )


class CareTaskMessage(UUIDPrimaryKeyMixin, Base):
    """A message on a care task. Internal messages never reach patients or the assistant."""

    __tablename__ = "care_task_messages"

    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("care_tasks.id", ondelete="CASCADE"), index=True, nullable=False
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    author_role: Mapped[str] = mapped_column(String(32), nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    visibility: Mapped[MessageVisibility] = mapped_column(
        make_enum(MessageVisibility, name="care_message_visibility_enum"),
        default=MessageVisibility.PATIENT,
        index=True,
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    read_by_patient_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    task = relationship("CareTask", back_populates="messages")
