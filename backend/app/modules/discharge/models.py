import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class DischargeApprovalStatus(str, enum.Enum):
    """Staff approval workflow status for discharge instructions."""

    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class Discharge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Staff-approved discharge summary and post-visit instructions."""

    __tablename__ = "discharges"

    visit_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("visits.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    discharged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    approved_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    source_language: Mapped[str] = mapped_column(String(10), default="en", nullable=False)
    approved_translations_json: Mapped[dict[str, str]] = mapped_column(
        JSONType, default=dict, nullable=False
    )
    approval_status: Mapped[DischargeApprovalStatus] = mapped_column(
        make_enum(DischargeApprovalStatus, name="discharge_approval_status_enum"),
        default=DischargeApprovalStatus.DRAFT,
        index=True,
        nullable=False,
    )
    approved_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    visit = relationship("Visit", back_populates="discharge")
    approved_by_staff = relationship("User")
