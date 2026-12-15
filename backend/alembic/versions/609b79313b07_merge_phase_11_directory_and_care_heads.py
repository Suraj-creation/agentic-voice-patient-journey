"""merge phase 11 directory and care heads

Revision ID: 609b79313b07
Revises: b1a7d3c9e402, b2c4e8a1d7f3
Create Date: 2026-12-15 04:28:24.121114
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '609b79313b07'
down_revision: str | Sequence[str] | None = ('b1a7d3c9e402', 'b2c4e8a1d7f3')
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
