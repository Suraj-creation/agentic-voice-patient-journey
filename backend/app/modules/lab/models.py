import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, make_enum


class LabOrderStatus(str, enum.Enum):
    ORDERED = "ordered"
    SCHEDULED = "scheduled"
    SAMPLE_COLLECTED = "sample_collected"
    RESULTED = "resulted"
    RELEASED = "released"


class LabOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "lab_orders"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    ordering_doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctors.id", ondelete="SET NULL"), index=True, nullable=True
    )
    test_name: Mapped[str] = mapped_column(String(200), nullable=False)
    prep_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[LabOrderStatus] = mapped_column(
        make_enum(LabOrderStatus, name="lab_order_status_enum"),
        default=LabOrderStatus.ORDERED,
        index=True,
        nullable=False,
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Staff-only note (never shown to patients).
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    results = relationship(
        "LabResult",
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="LabResult.sort_order",
    )
    patient = relationship("Patient")
    ordering_doctor = relationship("Doctor")

    @property
    def ordering_doctor_name(self) -> str | None:
        return self.ordering_doctor.full_name if self.ordering_doctor else None


class LabResult(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "lab_results"

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("lab_orders.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)
    analyte: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[str] = mapped_column(String(64), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reference_range: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # "normal", "low", "high" or "critical" as entered by lab staff; never interpreted here.
    flag: Mapped[str | None] = mapped_column(String(16), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    order = relationship("LabOrder", back_populates="results")
