"""zalacznik 1 albo 2

Revision ID: fffeaa02ef79
Revises: 4f4447b7858b
Create Date: 2026-12-03 20:51:52.763905+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = 'fffeaa02ef79'
down_revision: str | None = '4f4447b7858b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_check_constraint(op.f("ck_entity_annex_1_or_2"), "entity", "annex IN (1, 2)")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_entity_annex_1_or_2"), "entity", type_="check")
