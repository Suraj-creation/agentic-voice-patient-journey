"""agent_checkpoints_and_state

Revision ID: e7a1c3f8b210
Revises: d4f8a91b23c0
Create Date: 2026-12-14 17:18:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = 'e7a1c3f8b210'
down_revision: str | Sequence[str] | None = 'd4f8a91b23c0'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_variant():
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')


def upgrade() -> None:
    op.create_table(
        'agent_checkpoints',
        sa.Column('thread_id', sa.String(length=128), nullable=False),
        sa.Column('checkpoint_ns', sa.String(length=128), nullable=False),
        sa.Column('checkpoint_id', sa.String(length=128), nullable=False),
        sa.Column('parent_checkpoint_id', sa.String(length=128), nullable=True),
        sa.Column('checkpoint_type', sa.String(length=64), nullable=False),
        sa.Column('checkpoint_blob', sa.Text(), nullable=False),
        sa.Column('metadata_json', _json_variant(), nullable=False),
        sa.Column('pending_writes_json', _json_variant(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_agent_checkpoints_checkpoint_id'),
        'agent_checkpoints',
        ['checkpoint_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_agent_checkpoints_created_at'),
        'agent_checkpoints',
        ['created_at'],
        unique=False,
    )
    op.create_index(
        op.f('ix_agent_checkpoints_thread_id'),
        'agent_checkpoints',
        ['thread_id'],
        unique=False,
    )
    op.create_index(
        'uq_agent_checkpoints_thread_ns_ck',
        'agent_checkpoints',
        ['thread_id', 'checkpoint_ns', 'checkpoint_id'],
        unique=True,
    )

    op.create_table(
        'agent_execution_states',
        sa.Column('conversation_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('patient_id', sa.Uuid(), nullable=False),
        sa.Column('journey_id', sa.Uuid(), nullable=True),
        sa.Column('current_journey_stage', sa.String(length=64), nullable=True),
        sa.Column('current_intent', sa.String(length=64), nullable=True),
        sa.Column('current_task', sa.String(length=120), nullable=True),
        sa.Column('extracted_entities_json', _json_variant(), nullable=False),
        sa.Column('pending_action_json', _json_variant(), nullable=True),
        sa.Column('pending_proposal_id', sa.Uuid(), nullable=True),
        sa.Column('approval_status', sa.String(length=32), nullable=False),
        sa.Column('executed_tools_json', _json_variant(), nullable=False),
        sa.Column('tool_results_json', _json_variant(), nullable=False),
        sa.Column('last_successful_operation', sa.String(length=120), nullable=True),
        sa.Column('remaining_subtasks_json', _json_variant(), nullable=False),
        sa.Column('conversation_language', sa.String(length=10), nullable=False),
        sa.Column('last_checkpoint_id', sa.String(length=128), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['ai_conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['journey_id'], ['patient_journeys.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_agent_execution_states_conversation_id'),
        'agent_execution_states',
        ['conversation_id'],
        unique=True,
    )
    op.create_index(
        op.f('ix_agent_execution_states_journey_id'),
        'agent_execution_states',
        ['journey_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_agent_execution_states_patient_id'),
        'agent_execution_states',
        ['patient_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_agent_execution_states_user_id'),
        'agent_execution_states',
        ['user_id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_agent_execution_states_user_id'), table_name='agent_execution_states')
    op.drop_index(op.f('ix_agent_execution_states_patient_id'), table_name='agent_execution_states')
    op.drop_index(op.f('ix_agent_execution_states_journey_id'), table_name='agent_execution_states')
    op.drop_index(
        op.f('ix_agent_execution_states_conversation_id'),
        table_name='agent_execution_states',
    )
    op.drop_table('agent_execution_states')

    op.drop_index('uq_agent_checkpoints_thread_ns_ck', table_name='agent_checkpoints')
    op.drop_index(op.f('ix_agent_checkpoints_thread_id'), table_name='agent_checkpoints')
    op.drop_index(op.f('ix_agent_checkpoints_created_at'), table_name='agent_checkpoints')
    op.drop_index(op.f('ix_agent_checkpoints_checkpoint_id'), table_name='agent_checkpoints')
    op.drop_table('agent_checkpoints')
