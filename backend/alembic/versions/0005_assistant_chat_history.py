"""Add assistant_conversations and assistant_messages tables for persistent private chat history

Revision ID: 0005_assistant_chat_history
Revises: 0004_notes_and_extraction_jobs
Create Date: 2026-12-24

Non-destructive migration: preserves all existing records.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0005_assistant_chat_history"
down_revision: Union[str, None] = "0004_notes_and_extraction_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "assistant_conversations" not in tables:
        op.create_table(
            "assistant_conversations",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(200), nullable=False, server_default="New Conversation"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_assistant_conversations_id", "assistant_conversations", ["id"])
        op.create_index("ix_assistant_conversations_user_id", "assistant_conversations", ["user_id"])
        op.create_index(
            "ix_assistant_conv_user_updated",
            "assistant_conversations",
            ["user_id", "updated_at"],
        )

    if "assistant_messages" not in tables:
        op.create_table(
            "assistant_messages",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column(
                "conversation_id",
                sa.Integer(),
                sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(20), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("source_references", sa.JSON(), nullable=True),
            sa.Column("retrieval_mode", sa.String(40), nullable=True),
            sa.Column("model_used", sa.String(120), nullable=True),
            sa.Column("cached", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("elapsed_ms", sa.Integer(), nullable=True),
            sa.Column("warning", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_assistant_messages_id", "assistant_messages", ["id"])
        op.create_index("ix_assistant_messages_conversation_id", "assistant_messages", ["conversation_id"])
        op.create_index(
            "ix_assistant_msg_conv_created",
            "assistant_messages",
            ["conversation_id", "created_at"],
        )


def downgrade() -> None:
    # Non-destructive downgrade: preserve existing records.
    pass
