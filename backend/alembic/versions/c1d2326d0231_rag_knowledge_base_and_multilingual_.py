"""rag_knowledge_base_and_multilingual_discharge

Revision ID: c1d2326d0231
Revises: 6882b051a8a4
Create Date: 2026-12-14 12:14:27.345739
"""
from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'c1d2326d0231'
down_revision: str | Sequence[str] | None = '6882b051a8a4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == 'postgresql'
    if is_pg:
        op.execute('CREATE EXTENSION IF NOT EXISTS vector')

    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')

    op.create_table('knowledge_documents',
    sa.Column('source_key', sa.String(length=255), nullable=False),
    sa.Column('title', sa.String(length=255), nullable=False),
    sa.Column('category', sa.String(length=100), nullable=False),
    sa.Column('language', sa.String(length=10), nullable=False),
    sa.Column('source_path', sa.String(length=500), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('is_approved_source', sa.Boolean(), nullable=False),
    sa.Column('metadata_json', json_type, nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_knowledge_documents_category'), 'knowledge_documents', ['category'], unique=False)
    op.create_index(op.f('ix_knowledge_documents_content_hash'), 'knowledge_documents', ['content_hash'], unique=False)
    op.create_index(op.f('ix_knowledge_documents_language'), 'knowledge_documents', ['language'], unique=False)
    op.create_index(op.f('ix_knowledge_documents_source_key'), 'knowledge_documents', ['source_key'], unique=True)
    op.create_table('knowledge_chunks',
    sa.Column('document_id', sa.Uuid(), nullable=False),
    sa.Column('chunk_index', sa.Integer(), nullable=False),
    sa.Column('section_heading', sa.String(length=255), nullable=True),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('token_count', sa.Integer(), nullable=False),
    sa.Column('embedding', pgvector.sqlalchemy.Vector(dim=768).with_variant(sa.JSON(), 'sqlite'), nullable=False),
    sa.Column('metadata_json', json_type, nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['document_id'], ['knowledge_documents.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_knowledge_chunks_document_id'), 'knowledge_chunks', ['document_id'], unique=False)
    if is_pg:
        op.execute(
            'CREATE INDEX ix_knowledge_chunks_embedding_hnsw '
            'ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)'
        )

    op.add_column(
        'discharges',
        sa.Column('source_language', sa.String(length=10), server_default='en', nullable=False),
    )
    op.add_column(
        'discharges',
        sa.Column(
            'approved_translations_json',
            json_type,
            server_default=sa.text("'{}'::jsonb") if is_pg else '{}',
            nullable=False,
        ),
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == 'postgresql'
    op.drop_column('discharges', 'approved_translations_json')
    op.drop_column('discharges', 'source_language')
    if is_pg:
        op.execute('DROP INDEX IF EXISTS ix_knowledge_chunks_embedding_hnsw')
    op.drop_index(op.f('ix_knowledge_chunks_document_id'), table_name='knowledge_chunks')
    op.drop_table('knowledge_chunks')
    op.drop_index(op.f('ix_knowledge_documents_source_key'), table_name='knowledge_documents')
    op.drop_index(op.f('ix_knowledge_documents_language'), table_name='knowledge_documents')
    op.drop_index(op.f('ix_knowledge_documents_content_hash'), table_name='knowledge_documents')
    op.drop_index(op.f('ix_knowledge_documents_category'), table_name='knowledge_documents')
    op.drop_table('knowledge_documents')
