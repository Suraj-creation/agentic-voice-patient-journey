"""expand_proposal_action_types

Revision ID: f1b2c3d4e5a6
Revises: e7a1c3f8b210
Create Date: 2026-12-14 17:32:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'f1b2c3d4e5a6'
down_revision: str | Sequence[str] | None = 'e7a1c3f8b210'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_TYPES = (
    "'BOOK_APPOINTMENT', 'CANCEL_APPOINTMENT', 'RESCHEDULE_APPOINTMENT', "
    "'SUBMIT_REGISTRATION', 'CHECK_IN_VISIT', 'UPDATE_PATIENT_PROFILE'"
)
_OLD_TYPES = "'BOOK_APPOINTMENT', 'CANCEL_APPOINTMENT', 'RESCHEDULE_APPOINTMENT'"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE ai_action_proposals DROP CONSTRAINT IF EXISTS '
            'ai_proposal_action_type_enum'
        )
        op.execute(
            'ALTER TABLE ai_action_proposals ALTER COLUMN action_type TYPE VARCHAR(32)'
        )
        op.execute(
            'ALTER TABLE ai_action_proposals ADD CONSTRAINT ai_proposal_action_type_enum '
            f'CHECK (action_type IN ({_NEW_TYPES}))'
        )
    else:
        new_enum = sa.Enum(
            'BOOK_APPOINTMENT',
            'CANCEL_APPOINTMENT',
            'RESCHEDULE_APPOINTMENT',
            'SUBMIT_REGISTRATION',
            'CHECK_IN_VISIT',
            'UPDATE_PATIENT_PROFILE',
            name='ai_proposal_action_type_enum',
            native_enum=False,
        )
        with op.batch_alter_table('ai_action_proposals') as batch_op:
            batch_op.alter_column(
                'action_type',
                existing_type=sa.String(length=22),
                type_=new_enum,
                existing_nullable=False,
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE ai_action_proposals DROP CONSTRAINT IF EXISTS '
            'ai_proposal_action_type_enum'
        )
        op.execute(
            'ALTER TABLE ai_action_proposals ADD CONSTRAINT ai_proposal_action_type_enum '
            f'CHECK (action_type IN ({_OLD_TYPES}))'
        )
    else:
        old_enum = sa.Enum(
            'BOOK_APPOINTMENT',
            'CANCEL_APPOINTMENT',
            'RESCHEDULE_APPOINTMENT',
            name='ai_proposal_action_type_enum',
            native_enum=False,
        )
        with op.batch_alter_table('ai_action_proposals') as batch_op:
            batch_op.alter_column(
                'action_type',
                existing_type=sa.String(length=32),
                type_=old_enum,
                existing_nullable=False,
            )
