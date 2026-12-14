"""workflow_notifications_and_types

Revision ID: d4f8a91b23c0
Revises: c1d2326d0231
Create Date: 2026-12-14 12:28:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd4f8a91b23c0'
down_revision: str | Sequence[str] | None = 'c1d2326d0231'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_TYPES = (
    "'appointment_confirmation', 'appointment_reminder', 'registration_update', "
    "'queue_update', 'discharge_summary', 'follow_up_reminder', 'general'"
)
_OLD_TYPES = (
    "'appointment_reminder', 'queue_update', 'discharge_summary', "
    "'follow_up_reminder', 'general'"
)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == 'postgresql'
    if is_pg:
        op.execute('ALTER TABLE notifications DROP CONSTRAINT IF EXISTS notification_type_enum')
        op.execute('ALTER TABLE notifications ALTER COLUMN notification_type TYPE VARCHAR(32)')
        op.execute(
            f'ALTER TABLE notifications ADD CONSTRAINT notification_type_enum '
            f'CHECK (notification_type IN ({_NEW_TYPES}))'
        )
        op.add_column(
            'notifications',
            sa.Column('is_read', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        )
    else:
        with op.batch_alter_table('notifications') as batch_op:
            batch_op.alter_column(
                'notification_type',
                existing_type=sa.String(length=20),
                type_=sa.String(length=32),
                existing_nullable=False,
            )
            batch_op.add_column(
                sa.Column('is_read', sa.Boolean(), server_default=sa.text('0'), nullable=False)
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == 'postgresql'
    if is_pg:
        op.drop_column('notifications', 'is_read')
        op.execute('ALTER TABLE notifications DROP CONSTRAINT IF EXISTS notification_type_enum')
        op.execute(
            "UPDATE notifications SET notification_type = 'general' "
            "WHERE notification_type IN ('appointment_confirmation', 'registration_update')"
        )
        op.execute('ALTER TABLE notifications ALTER COLUMN notification_type TYPE VARCHAR(20)')
        op.execute(
            f'ALTER TABLE notifications ADD CONSTRAINT notification_type_enum '
            f'CHECK (notification_type IN ({_OLD_TYPES}))'
        )
    else:
        with op.batch_alter_table('notifications') as batch_op:
            batch_op.drop_column('is_read')
            batch_op.alter_column(
                'notification_type',
                existing_type=sa.String(length=32),
                type_=sa.String(length=20),
                existing_nullable=False,
            )
