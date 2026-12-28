"""dziennik zmian tylko do dopisywania – także w bazie

Aplikacja pilnuje tego w app/models/guards.py, ale tylko dla zmian przez ORM. Wyzwalacz odrzuca
UPDATE, DELETE i TRUNCATE również z zapytań SQL. Właściciel tabeli może wyzwalacz usunąć –
to ochrona przed pomyłką i błędem w kodzie, nie przed administratorem bazy.

Revision ID: 9c1d5e7a40b2
Revises: 25b3cd00317b
Create Date: 2026-12-28 12:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op


revision: str = '9c1d5e7a40b2'
down_revision: str | None = '25b3cd00317b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Dziennik zmian jest tylko do dopisywania';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER audit_log_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_append_only ON audit_log")
    op.execute("DROP FUNCTION audit_log_append_only()")
