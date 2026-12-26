"""Add action item ownership/priority/history and query performance indexes

Revision ID: 0003_task_ownership_and_indexes
Revises: 0002_standard_postgres_json_rag
Create Date: 2026-12-24

Non-destructive migration: preserves all existing records.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0003_task_ownership_and_indexes"
down_revision: Union[str, None] = "0002_standard_postgres_json_rag"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)

    # 1. Extend PostgreSQL action_item_status enum safely (outside transaction if needed via autocommit_block)
    if dialect == "postgresql":
        with op.get_context().autocommit_block():
            bind.execute(sa.text("ALTER TYPE action_item_status ADD VALUE IF NOT EXISTS 'NOT_STARTED'"))
            bind.execute(sa.text("ALTER TYPE action_item_status ADD VALUE IF NOT EXISTS 'BLOCKED'"))

    # 2. Add priority and created_by_id columns to action_items if missing
    if "action_items" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("action_items")}
        if "priority" not in cols:
            if dialect == "postgresql":
                bind.execute(
                    sa.text(
                        "ALTER TABLE action_items ADD COLUMN priority issue_priority NOT NULL DEFAULT 'MEDIUM'"
                    )
                )
            else:
                op.add_column(
                    "action_items",
                    sa.Column("priority", sa.String(20), nullable=False, server_default="MEDIUM"),
                )
        if "created_by_id" not in cols:
            op.add_column(
                "action_items",
                sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            )

        # Normalize legacy pending/overdue statuses to NOT_STARTED (overdue is computed dynamically from due_date)
        if dialect == "postgresql":
            bind.execute(
                sa.text(
                    "UPDATE action_items SET status = 'NOT_STARTED' "
                    "WHERE status::text IN ('PENDING', 'OVERDUE')"
                )
            )
            # Backfill owner_user_id from matching user full_name when null
            bind.execute(
                sa.text(
                    "UPDATE action_items a SET owner_user_id = u.id "
                    "FROM users u "
                    "WHERE a.owner_user_id IS NULL AND a.owner_name IS NOT NULL "
                    "AND LOWER(TRIM(a.owner_name)) = LOWER(TRIM(u.full_name))"
                )
            )

    # 3. Create action_item_history table if missing
    if "action_item_history" not in inspector.get_table_names():
        op.create_table(
            "action_item_history",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("action_item_id", sa.Integer(), sa.ForeignKey("action_items.id", ondelete="CASCADE"), nullable=False),
            sa.Column("changed_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("changed_by_name", sa.String(150), nullable=False),
            sa.Column("event_type", sa.String(40), nullable=False),
            sa.Column("previous_status", sa.String(40), nullable=True),
            sa.Column("new_status", sa.String(40), nullable=True),
            sa.Column("previous_owner", sa.String(200), nullable=True),
            sa.Column("new_owner", sa.String(200), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_action_item_history_action_item_id", "action_item_history", ["action_item_id"])
        op.create_index("ix_action_item_history_created_at", "action_item_history", ["created_at"])

    # 4. Create performance indexes idempotently
    if dialect == "postgresql":
        indexes = [
            "CREATE INDEX IF NOT EXISTS ix_mom_dept_created ON mom_documents (department_id, created_at)",
            "CREATE INDEX IF NOT EXISTS ix_mom_dept_status ON mom_documents (department_id, extraction_status)",
            "CREATE INDEX IF NOT EXISTS ix_issue_dept_status_priority ON issues (department_id, status, priority)",
            "CREATE INDEX IF NOT EXISTS ix_issue_dept_updated ON issues (department_id, updated_at)",
            "CREATE INDEX IF NOT EXISTS ix_action_status_due ON action_items (status, due_date)",
            "CREATE INDEX IF NOT EXISTS ix_action_owner_user ON action_items (owner_user_id)",
            "CREATE INDEX IF NOT EXISTS ix_action_priority ON action_items (priority)",
            "CREATE INDEX IF NOT EXISTS ix_proposal_dept_status_updated ON proposals (department_id, status, updated_at)",
            "CREATE INDEX IF NOT EXISTS ix_proposal_submitted_by ON proposals (submitted_by_id)",
            "CREATE INDEX IF NOT EXISTS ix_history_dept_date ON decision_history (department_id, event_date)",
        ]
        for sql in indexes:
            bind.execute(sa.text(sql))


def downgrade() -> None:
    # Non-destructive downgrade: preserve existing records and enum values.
    pass
