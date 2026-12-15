"""Record patient decisions for voice processing."""

import sqlalchemy as sa

from alembic import op

revision = "5711ef49bd04"
down_revision = "f1b2c3d4e5a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "voice_consent_events",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("notice_id", sa.String(64), nullable=False),
        sa.Column("notice_text", sa.Text(), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_voice_consent_events_user_id_id", "voice_consent_events", ["user_id", "id"])


def downgrade() -> None:
    op.drop_index("ix_voice_consent_events_user_id_id", table_name="voice_consent_events")
    op.drop_table("voice_consent_events")
