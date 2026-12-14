import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class QueueStatus(str, enum.Enum):
    """Department waiting queue status."""

    WAITING = "waiting"
    CALLED = "called"
    SERVING = "serving"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class QueueEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Sequential outpatient department queue entry for an active visit."""

    __tablename__ = "queue_entries"
    __table_args__ = (
        CheckConstraint("queue_number > 0", name="ck_queue_number_positive"),
        UniqueConstraint(
            "department_id",
            "queue_date",
            "queue_number",
            name="uq_queue_entries_dept_date_num",
        ),
    )

    visit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    queue_date: Mapped[date] = mapped_column(Date, index=True, nullable=False)
    queue_number: Mapped[int] = mapped_column(Integer, nullable=False)
    ticket_code: Mapped[str] = mapped_column(String(24), index=True, nullable=False)
    status: Mapped[QueueStatus] = mapped_column(
        make_enum(QueueStatus, name="queue_status_enum"),
        default=QueueStatus.WAITING,
        index=True,
        nullable=False,
    )
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    visit = relationship("Visit", back_populates="queue_entry")
    department = relationship("Department", back_populates="queue_entries")
