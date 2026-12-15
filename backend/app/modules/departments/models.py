from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


class Department(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Hospital clinical or outpatient department (FHIR Location/Organization aligned)."""

    __tablename__ = "departments"

    code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    floor_location: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Patient-vocabulary words that point at this department (never a diagnosis).
    symptom_keywords: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    # False for service departments (Emergency, Radiology, Laboratory, Pharmacy): no OPD booking.
    is_opd: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    doctors = relationship("Doctor", back_populates="department")
    queue_entries = relationship("QueueEntry", back_populates="department")
