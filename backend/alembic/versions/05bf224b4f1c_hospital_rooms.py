"""Create the hospital room directory.

Revision ID: 05bf224b4f1c
Revises: 1da903a0d254
"""

import sqlalchemy as sa

from alembic import op
from app.db.base import JSONType

revision = "05bf224b4f1c"
down_revision = "1da903a0d254"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hospital_rooms",
        sa.Column("code", sa.String(8), primary_key=True),
        sa.Column("floor", sa.Integer(), nullable=False),
        sa.Column("block", sa.String(1), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("department_id", sa.Uuid(), sa.ForeignKey("departments.id", ondelete="SET NULL")),
        sa.Column("department_entry", sa.Boolean(), nullable=False),
        sa.Column("aliases", JSONType, nullable=False),
        sa.CheckConstraint("floor BETWEEN -2 AND 8", name="ck_hospital_room_floor"),
        sa.CheckConstraint("block IN ('A', 'B', 'C', 'D')", name="ck_hospital_room_block"),
    )
    op.create_index("ix_hospital_rooms_department_id", "hospital_rooms", ["department_id"])


def downgrade() -> None:
    op.drop_index("ix_hospital_rooms_department_id", table_name="hospital_rooms")
    op.drop_table("hospital_rooms")
