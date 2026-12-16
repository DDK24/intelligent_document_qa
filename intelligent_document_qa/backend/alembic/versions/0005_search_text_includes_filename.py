"""阶段六：关键词检索文本纳入文件名

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16

背景：用户常用文件名指代文档（「我的专利」「那份合同」），而正文未必包含该词。
0004 的 search_text 只取分块正文，导致这类查询在关键词检索中直接落空。
本迁移按新口径（文件名 + 正文）回填已有分块；search_tsv 为生成列，会自动重算。
"""
from alembic import op
import sqlalchemy as sa

from app.ai.tokenize import search_text_for

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_BATCH = 500


def _rebuild(include_filename: bool) -> None:
    conn = op.get_bind()
    last = None
    while True:
        sql = (
            "SELECT c.id, d.filename, c.content FROM document_chunks c "
            "JOIN documents d ON d.id = c.document_id "
            + ("" if last is None else "WHERE c.id > :last ")
            + "ORDER BY c.id LIMIT :limit"
        )
        params = {"limit": _BATCH} if last is None else {"last": last, "limit": _BATCH}
        rows = conn.execute(sa.text(sql), params).all()
        if not rows:
            break
        for row in rows:
            text = f"{row.filename}\n{row.content}" if include_filename else row.content
            conn.execute(
                sa.text("UPDATE document_chunks SET search_text = :t WHERE id = :i"),
                {"t": search_text_for(text) or " ", "i": row.id},
            )
        last = rows[-1].id


def upgrade() -> None:
    _rebuild(include_filename=True)


def downgrade() -> None:
    _rebuild(include_filename=False)
