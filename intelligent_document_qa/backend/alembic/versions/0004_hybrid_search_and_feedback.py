"""阶段五：关键词检索列/索引、回答反馈

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR

from app.ai.tokenize import search_text_for

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("search_text", sa.Text(), nullable=True))
    op.add_column(
        "document_chunks",
        sa.Column("search_tsv", TSVECTOR(),
                  sa.Computed("to_tsvector('simple', coalesce(search_text, ''))", persisted=True), nullable=True),
    )
    # 回填已有分块（分批，避免一次性占用过多内存）
    conn = op.get_bind()
    while True:
        rows = conn.execute(sa.text(
            "SELECT id, content FROM document_chunks WHERE search_text IS NULL LIMIT 500")).all()
        if not rows:
            break
        for row in rows:
            conn.execute(sa.text("UPDATE document_chunks SET search_text = :t WHERE id = :i"),
                         {"t": search_text_for(row.content) or " ", "i": row.id})
    op.create_index("ix_document_chunks_search_tsv", "document_chunks", ["search_tsv"], postgresql_using="gin")

    op.create_table(
        "message_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("message_id", "user_id", name="uq_feedback_message_user"),
    )
    op.create_index("ix_message_feedback_message_id", "message_feedback", ["message_id"])
    op.create_index("ix_message_feedback_user_id", "message_feedback", ["user_id"])


def downgrade() -> None:
    op.drop_table("message_feedback")
    op.drop_index("ix_document_chunks_search_tsv", table_name="document_chunks")
    op.drop_column("document_chunks", "search_tsv")
    op.drop_column("document_chunks", "search_text")
