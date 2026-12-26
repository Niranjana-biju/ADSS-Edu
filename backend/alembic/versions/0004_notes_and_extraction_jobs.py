"""Add personal_notes table and MOM background extraction job progress columns

Revision ID: 0004_notes_and_extraction_jobs
Revises: 0003_task_ownership_and_indexes
Create Date: 2026-12-24

Non-destructive migration: preserves all existing records.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0004_notes_and_extraction_jobs"
down_revision: Union[str, None] = "0003_task_ownership_and_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)

    # 1. Add background extraction job columns to mom_documents
    if "mom_documents" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("mom_documents")}
        if "job_status" not in cols:
            op.add_column("mom_documents", sa.Column("job_status", sa.String(40), nullable=False, server_default="uploaded"))
        if "job_current_meeting" not in cols:
            op.add_column("mom_documents", sa.Column("job_current_meeting", sa.Integer(), nullable=False, server_default="0"))
        if "job_total_meetings" not in cols:
            op.add_column("mom_documents", sa.Column("job_total_meetings", sa.Integer(), nullable=False, server_default="0"))
        if "job_current_label" not in cols:
            op.add_column("mom_documents", sa.Column("job_current_label", sa.String(250), nullable=True))
        if "job_progress_message" not in cols:
            op.add_column("mom_documents", sa.Column("job_progress_message", sa.String(500), nullable=True))
        if "job_started_at" not in cols:
            op.add_column("mom_documents", sa.Column("job_started_at", sa.DateTime(timezone=True), nullable=True))
        if "job_completed_at" not in cols:
            op.add_column("mom_documents", sa.Column("job_completed_at", sa.DateTime(timezone=True), nullable=True))

        # Backfill job_status cleanly from existing extraction_status
        if dialect == "postgresql":
            bind.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_mom_documents_job_status ON mom_documents (job_status)"))
            bind.execute(sa.text("""
                UPDATE mom_documents SET
                  job_status = CASE
                    WHEN is_verified = true THEN 'completed'
                    WHEN extraction_status::text IN ('AWAITING_VERIFICATION', 'MANUAL_ENTRY') THEN 'review_required'
                    WHEN extraction_status::text = 'PROCESSING' THEN 'extracting'
                    WHEN extraction_status::text = 'FAILED' THEN 'failed'
                    ELSE 'uploaded'
                  END,
                  job_total_meetings = meeting_count,
                  job_current_meeting = CASE WHEN is_verified = true THEN meeting_count ELSE 0 END
            """))

    # 2. Create personal_notes table (strictly private to owner)
    if "personal_notes" not in inspector.get_table_names():
        op.create_table(
            "personal_notes",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("action_item_id", sa.Integer(), sa.ForeignKey("action_items.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(200), nullable=True),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_personal_notes_owner_id", "personal_notes", ["owner_id"])
        op.create_index("ix_personal_notes_action_item_id", "personal_notes", ["action_item_id"])
        op.create_index("ix_personal_notes_owner_updated", "personal_notes", ["owner_id", "updated_at"])
        op.create_index("ix_personal_notes_owner_task", "personal_notes", ["owner_id", "action_item_id"])


def downgrade() -> None:
    # Non-destructive downgrade: preserve existing records.
    pass
