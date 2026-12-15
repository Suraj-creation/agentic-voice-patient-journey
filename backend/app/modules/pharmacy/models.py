import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, make_enum, utc_now


class PrescriptionStatus(str, enum.Enum):
    ISSUED = "issued"
    SENT_TO_PHARMACY = "sent_to_pharmacy"
    READY = "ready"
    DISPENSED = "dispensed"
    CANCELLED = "cancelled"


class Prescription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "prescriptions"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("doctors.id", ondelete="SET NULL"), index=True, nullable=True
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    status: Mapped[PrescriptionStatus] = mapped_column(
        make_enum(PrescriptionStatus, name="prescription_status_enum"),
        default=PrescriptionStatus.ISSUED,
        index=True,
        nullable=False,
    )
    # [{drug, strength, form, dose, frequency, duration, quantity}]
    items: Mapped[list] = mapped_column(JSONType, nullable=False, default=list)
    # Pharmacist note shown to the patient (pickup instructions, substitutions to discuss).
    pharmacy_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    quote_total: Mapped[int | None] = mapped_column(Integer, nullable=True)  # INR

    patient = relationship("Patient")
    doctor = relationship("Doctor")
