"""Doctor profiles, department keywords/OPD flag, audit_events (phase 11, B1)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "b1a7d3c9e402"
down_revision = "5711ef49bd04"
branch_labels = None
depends_on = None


def _json() -> sa.types.TypeEngine:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


_EMPTY = sa.text("'[]'")


def upgrade() -> None:
    with op.batch_alter_table("doctors") as b:
        b.add_column(sa.Column("qualifications", sa.String(255), nullable=True))
        b.add_column(sa.Column("bio", sa.Text(), nullable=True))
        b.add_column(sa.Column("years_experience", sa.Integer(), nullable=True))
        b.add_column(sa.Column("languages", _json(), nullable=False, server_default=_EMPTY))
        b.add_column(
            sa.Column("conditions_treated", _json(), nullable=False, server_default=_EMPTY)
        )
        b.add_column(
            sa.Column("consultation_modes", _json(), nullable=False, server_default=_EMPTY)
        )
        b.add_column(sa.Column("consultation_fee", sa.Integer(), nullable=True))
        b.add_column(sa.Column("room", sa.String(120), nullable=True))
    with op.batch_alter_table("departments") as b:
        b.add_column(
            sa.Column("symptom_keywords", _json(), nullable=False, server_default=_EMPTY)
        )
        b.add_column(
            sa.Column("is_opd", sa.Boolean(), nullable=False, server_default=sa.true())
        )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_actor_user_id", "audit_events", ["actor_user_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_entity", "audit_events", ["entity"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_events")
    with op.batch_alter_table("departments") as b:
        b.drop_column("is_opd")
        b.drop_column("symptom_keywords")
    with op.batch_alter_table("doctors") as b:
        for col in (
            "room",
            "consultation_fee",
            "consultation_modes",
            "conditions_treated",
            "languages",
            "years_experience",
            "bio",
            "qualifications",
        ):
            b.drop_column(col)
