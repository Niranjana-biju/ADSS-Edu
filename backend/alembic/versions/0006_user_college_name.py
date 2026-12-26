"""Add college_name column to users table for manual Faculty registration

Revision ID: 0006_user_college_name
Revises: 0005_assistant_chat_history
Create Date: 2026-12-24

Non-destructive migration: preserves all existing user records and passwords.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0006_user_college_name"
down_revision: Union[str, None] = "0005_assistant_chat_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("users")}
        if "college_name" not in cols:
            op.add_column("users", sa.Column("college_name", sa.String(200), nullable=True))


def downgrade() -> None:
    # Non-destructive downgrade: preserve existing user data.
    pass
