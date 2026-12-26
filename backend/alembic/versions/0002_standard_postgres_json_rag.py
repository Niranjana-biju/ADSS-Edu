"""Ensure embedding_json column exists for standard PostgreSQL JSON cosine RAG

Revision ID: 0002_standard_postgres_json_rag
Revises: 0001_initial_schema
Create Date: 2026-12-23

Non-destructive migration: preserves all existing data and never drops columns or tables.
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_standard_postgres_json_rag"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "document_embeddings" in inspector.get_table_names():
        existing_cols = {c["name"] for c in inspector.get_columns("document_embeddings")}
        if "embedding_json" not in existing_cols:
            op.add_column("document_embeddings", sa.Column("embedding_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Non-destructive downgrade: keep embedding_json and all stored data intact.
    pass
