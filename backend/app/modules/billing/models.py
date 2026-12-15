import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, make_enum, utc_now


class InvoiceStatus(str, enum.Enum):
    UNPAID = "unpaid"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    WAIVED = "waived"


class PaymentMethod(str, enum.Enum):
    COUNTER_CASH = "counter_cash"
    COUNTER_CARD = "counter_card"
    UPI_AT_COUNTER = "upi_at_counter"
    INSURANCE = "insurance"


class Invoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "invoices"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patients.id", ondelete="CASCADE"), index=True, nullable=False
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("visits.id", ondelete="SET NULL"), nullable=True
    )
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True
    )
    items: Mapped[list] = mapped_column(
        JSONType, nullable=False, default=list
    )  # [{description, amount}]
    total: Mapped[int] = mapped_column(Integer, nullable=False)  # INR
    insurance_covered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    patient_due: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[InvoiceStatus] = mapped_column(
        make_enum(InvoiceStatus, name="invoice_status_enum"),
        default=InvoiceStatus.UNPAID,
        index=True,
        nullable=False,
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Staff-only note (never shown to patients).
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    payments = relationship(
        "Payment",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="Payment.recorded_at",
    )
    patient = relationship("Patient")


class Payment(UUIDPrimaryKeyMixin, Base):
    """A payment recorded by billing staff at the counter (no online gateway in this phase)."""

    __tablename__ = "payments"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True, nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[PaymentMethod] = mapped_column(
        make_enum(PaymentMethod, name="payment_method_enum"), nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recorded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    invoice = relationship("Invoice", back_populates="payments")
