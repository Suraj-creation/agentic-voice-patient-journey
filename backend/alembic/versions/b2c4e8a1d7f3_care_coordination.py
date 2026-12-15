"""care coordination: care tasks, lab, pharmacy, billing and service-staff roles

Revision ID: b2c4e8a1d7f3
Revises: 5711ef49bd04
Create Date: 2026-12-15 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b2c4e8a1d7f3"
down_revision: str | Sequence[str] | None = "5711ef49bd04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _enum(name: str, *values: str) -> sa.Enum:
    # Mirrors app.db.base.make_enum: portable VARCHAR, no native enum, no CHECK constraint.
    return sa.Enum(*values, name=name, native_enum=False)


def _pk_and_stamps(with_stamps: bool = True) -> list[sa.Column]:
    cols: list[sa.Column] = [sa.Column("id", sa.Uuid(), primary_key=True)]
    if with_stamps:
        cols += [
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        ]
    return cols


def upgrade() -> None:
    bind = op.get_bind()

    # users.role is a non-native enum stored as VARCHAR(12) ('receptionist' is the longest).
    # 'lab_technician' needs 14. SQLite does not enforce VARCHAR length; PostgreSQL does.
    # A CHECK constraint may exist on PostgreSQL (see d4f8a91b23c0 for the notifications enum).
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS user_role_enum")
        op.execute("ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(14)")

    op.create_table(
        "care_tasks",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column(
            "queue",
            _enum(
                "care_queue_enum", "doctor", "nursing", "pharmacy", "lab", "billing", "front_desk"
            ),
            nullable=False,
        ),
        sa.Column(
            "kind",
            _enum(
                "care_task_kind_enum",
                "question",
                "consult",
                "callback",
                "refill",
                "report_request",
                "billing_query",
                "outbound",
            ),
            nullable=False,
        ),
        sa.Column("assigned_doctor_id", sa.Uuid(), nullable=True),
        sa.Column("assigned_user_id", sa.Uuid(), nullable=True),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column(
            "consult_mode",
            _enum("care_consult_mode_enum", "in_person", "video", "phone"),
            nullable=True,
        ),
        sa.Column("preferred_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("meeting_url", sa.String(length=500), nullable=True),
        sa.Column(
            "status",
            _enum(
                "care_task_status_enum",
                "open",
                "in_progress",
                "waiting_patient",
                "scheduled",
                "resolved",
                "declined",
                "cancelled",
                "escalated",
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            _enum("care_task_priority_enum", "routine", "soon", "urgent"),
            nullable=False,
        ),
        sa.Column("escalate_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("related_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_pk_and_stamps(),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_doctor_id"], ["doctors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    for col in (
        "patient_id",
        "queue",
        "kind",
        "assigned_doctor_id",
        "assigned_user_id",
        "status",
        "escalate_after",
    ):
        op.create_index(f"ix_care_tasks_{col}", "care_tasks", [col])

    op.create_table(
        "care_task_messages",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("author_user_id", sa.Uuid(), nullable=True),
        sa.Column("author_role", sa.String(length=32), nullable=False),
        sa.Column("author_name", sa.String(length=150), nullable=True),
        sa.Column(
            "visibility",
            _enum("care_message_visibility_enum", "patient", "internal"),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_by_patient_at", sa.DateTime(timezone=True), nullable=True),
        *_pk_and_stamps(with_stamps=False),
        sa.ForeignKeyConstraint(["task_id"], ["care_tasks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_care_task_messages_task_id", "care_task_messages", ["task_id"])
    op.create_index("ix_care_task_messages_visibility", "care_task_messages", ["visibility"])

    op.create_table(
        "lab_orders",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("ordering_doctor_id", sa.Uuid(), nullable=True),
        sa.Column("test_name", sa.String(length=200), nullable=False),
        sa.Column("prep_instructions", sa.Text(), nullable=True),
        sa.Column(
            "status",
            _enum(
                "lab_order_status_enum",
                "ordered",
                "scheduled",
                "sample_collected",
                "resulted",
                "released",
            ),
            nullable=False,
        ),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_pk_and_stamps(),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ordering_doctor_id"], ["doctors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    for col in ("patient_id", "ordering_doctor_id", "status"):
        op.create_index(f"ix_lab_orders_{col}", "lab_orders", [col])

    op.create_table(
        "lab_results",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("analyte", sa.String(length=120), nullable=False),
        sa.Column("value", sa.String(length=64), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column("reference_range", sa.String(length=64), nullable=True),
        sa.Column("flag", sa.String(length=16), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by_user_id", sa.Uuid(), nullable=True),
        *_pk_and_stamps(with_stamps=False),
        sa.ForeignKeyConstraint(["order_id"], ["lab_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["released_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_lab_results_order_id", "lab_results", ["order_id"])

    op.create_table(
        "prescriptions",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("doctor_id", sa.Uuid(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            _enum(
                "prescription_status_enum",
                "issued",
                "sent_to_pharmacy",
                "ready",
                "dispensed",
                "cancelled",
            ),
            nullable=False,
        ),
        sa.Column("items", JSONType, nullable=False),
        sa.Column("pharmacy_note", sa.Text(), nullable=True),
        sa.Column("quote_total", sa.Integer(), nullable=True),
        *_pk_and_stamps(),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["doctor_id"], ["doctors.id"], ondelete="SET NULL"),
    )
    for col in ("patient_id", "doctor_id", "status"):
        op.create_index(f"ix_prescriptions_{col}", "prescriptions", [col])

    op.create_table(
        "invoices",
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("visit_id", sa.Uuid(), nullable=True),
        sa.Column("appointment_id", sa.Uuid(), nullable=True),
        sa.Column("items", JSONType, nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("insurance_covered", sa.Integer(), nullable=False),
        sa.Column("patient_due", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            _enum("invoice_status_enum", "unpaid", "partially_paid", "paid", "waived"),
            nullable=False,
        ),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_pk_and_stamps(),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["visit_id"], ["visits.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["appointment_id"], ["appointments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_invoices_patient_id", "invoices", ["patient_id"])
    op.create_index("ix_invoices_status", "invoices", ["status"])

    op.create_table(
        "payments",
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column(
            "method",
            _enum(
                "payment_method_enum",
                "counter_cash",
                "counter_card",
                "upi_at_counter",
                "insurance",
            ),
            nullable=False,
        ),
        sa.Column("reference", sa.String(length=64), nullable=True),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        *_pk_and_stamps(with_stamps=False),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recorded_by_user_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])


def downgrade() -> None:
    # users.role stays VARCHAR(14): widening is harmless. Accounts holding the new roles must
    # be removed or re-assigned by hand before running an older build against this database.
    op.drop_table("payments")
    op.drop_table("invoices")
    op.drop_table("prescriptions")
    op.drop_table("lab_results")
    op.drop_table("lab_orders")
    op.drop_table("care_task_messages")
    op.drop_table("care_tasks")
