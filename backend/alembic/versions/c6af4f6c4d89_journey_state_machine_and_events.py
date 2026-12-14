"""journey_state_machine_and_events

Revision ID: c6af4f6c4d89
Revises: f3456f9d50f7
Create Date: 2026-12-14 11:54:50.059562
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'c6af4f6c4d89'
down_revision: str | Sequence[str] | None = 'f3456f9d50f7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    op.create_table(
        'journey_events',
        sa.Column('journey_id', sa.Uuid(), nullable=False),
        sa.Column(
            'from_stage',
            sa.Enum(
                'ENQUIRY',
                'APPOINTMENT',
                'REGISTRATION',
                'VISIT',
                'DISCHARGE',
                'FOLLOW_UP',
                'COMPLETED',
                name='journey_event_from_stage_enum',
                native_enum=False,
            ),
            nullable=True,
        ),
        sa.Column(
            'to_stage',
            sa.Enum(
                'ENQUIRY',
                'APPOINTMENT',
                'REGISTRATION',
                'VISIT',
                'DISCHARGE',
                'FOLLOW_UP',
                'COMPLETED',
                name='journey_event_to_stage_enum',
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column(
            'from_status',
            sa.Enum(
                'active',
                'interrupted',
                'on_hold',
                'completed',
                'cancelled',
                name='journey_event_from_status_enum',
                native_enum=False,
            ),
            nullable=True,
        ),
        sa.Column(
            'to_status',
            sa.Enum(
                'active',
                'interrupted',
                'on_hold',
                'completed',
                'cancelled',
                name='journey_event_to_status_enum',
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column(
            'trigger_source',
            sa.Enum(
                'patient_action',
                'staff_action',
                'staff_override',
                'system',
                name='journey_trigger_source_enum',
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column('actor_user_id', sa.Uuid(), nullable=True),
        sa.Column('actor_role', sa.String(length=32), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column(
            'metadata_json',
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
            nullable=False,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['journey_id'], ['patient_journeys.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_journey_events_actor_user_id'), 'journey_events', ['actor_user_id'], unique=False
    )
    op.create_index(
        op.f('ix_journey_events_created_at'), 'journey_events', ['created_at'], unique=False
    )
    op.create_index(
        op.f('ix_journey_events_event_type'), 'journey_events', ['event_type'], unique=False
    )
    op.create_index(
        op.f('ix_journey_events_journey_id'), 'journey_events', ['journey_id'], unique=False
    )
    op.create_index(
        op.f('ix_journey_events_to_stage'), 'journey_events', ['to_stage'], unique=False
    )

    op.add_column(
        'patient_journeys', sa.Column('interruption_reason', sa.String(length=500), nullable=True)
    )
    op.add_column(
        'patient_journeys', sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True)
    )

    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE patient_journeys DROP CONSTRAINT IF EXISTS journey_stage_enum'
        )
        op.execute(
            'ALTER TABLE patient_journeys DROP CONSTRAINT IF EXISTS journey_status_enum'
        )
        op.alter_column(
            'patient_journeys',
            'current_stage',
            existing_type=sa.VARCHAR(length=20),
            type_=sa.String(length=20),
            existing_nullable=False,
        )
        op.alter_column(
            'patient_journeys',
            'status',
            existing_type=sa.VARCHAR(length=9),
            type_=sa.String(length=16),
            existing_nullable=False,
        )
        op.create_check_constraint(
            'journey_stage_enum',
            'patient_journeys',
            "current_stage IN ('ENQUIRY', 'APPOINTMENT', 'REGISTRATION', 'VISIT', "
            "'DISCHARGE', 'FOLLOW_UP', 'COMPLETED')",
        )
        op.create_check_constraint(
            'journey_status_enum',
            'patient_journeys',
            "status IN ('active', 'interrupted', 'on_hold', 'completed', 'cancelled')",
        )
    else:
        with op.batch_alter_table('patient_journeys') as batch_op:
            batch_op.alter_column(
                'current_stage',
                existing_type=sa.VARCHAR(length=20),
                type_=sa.Enum(
                    'ENQUIRY',
                    'APPOINTMENT',
                    'REGISTRATION',
                    'VISIT',
                    'DISCHARGE',
                    'FOLLOW_UP',
                    'COMPLETED',
                    name='journey_stage_enum',
                    native_enum=False,
                ),
                existing_nullable=False,
            )
            batch_op.alter_column(
                'status',
                existing_type=sa.VARCHAR(length=9),
                type_=sa.Enum(
                    'active',
                    'interrupted',
                    'on_hold',
                    'completed',
                    'cancelled',
                    name='journey_status_enum',
                    native_enum=False,
                ),
                existing_nullable=False,
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE patient_journeys DROP CONSTRAINT IF EXISTS journey_stage_enum'
        )
        op.execute(
            'ALTER TABLE patient_journeys DROP CONSTRAINT IF EXISTS journey_status_enum'
        )
    else:
        with op.batch_alter_table('patient_journeys') as batch_op:
            batch_op.alter_column(
                'status',
                existing_type=sa.Enum(
                    'active',
                    'interrupted',
                    'on_hold',
                    'completed',
                    'cancelled',
                    name='journey_status_enum',
                    native_enum=False,
                ),
                type_=sa.VARCHAR(length=9),
                existing_nullable=False,
            )
            batch_op.alter_column(
                'current_stage',
                existing_type=sa.Enum(
                    'ENQUIRY',
                    'APPOINTMENT',
                    'REGISTRATION',
                    'VISIT',
                    'DISCHARGE',
                    'FOLLOW_UP',
                    'COMPLETED',
                    name='journey_stage_enum',
                    native_enum=False,
                ),
                type_=sa.VARCHAR(length=20),
                existing_nullable=False,
            )

    op.drop_column('patient_journeys', 'completed_at')
    op.drop_column('patient_journeys', 'interruption_reason')
    op.drop_index(op.f('ix_journey_events_to_stage'), table_name='journey_events')
    op.drop_index(op.f('ix_journey_events_journey_id'), table_name='journey_events')
    op.drop_index(op.f('ix_journey_events_event_type'), table_name='journey_events')
    op.drop_index(op.f('ix_journey_events_created_at'), table_name='journey_events')
    op.drop_index(op.f('ix_journey_events_actor_user_id'), table_name='journey_events')
    op.drop_table('journey_events')
