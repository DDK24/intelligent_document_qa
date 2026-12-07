"""更换 Embedding 维度：重建向量列与 HNSW 索引，并把所有文档标记为待重新索引。

用法：先在 .env 里改好 EMBEDDING_PROVIDER / EMBEDDING_MODEL / EMBEDDING_DIM，然后
    python -m scripts.reset_vector_dim --yes
完成后重启后端：启动时会自动重新处理所有“待处理”文档。
"""
import argparse
import sys

from sqlalchemy import text

from app.core.config import settings
from app.db import engine


def current_dim(conn) -> int | None:
    return conn.execute(text(
        "SELECT atttypmod FROM pg_attribute WHERE attrelid = 'document_chunks'::regclass AND attname = 'embedding'"
    )).scalar()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true", help="确认执行（会删除全部文本块及向量）")
    args = parser.parse_args()
    target = settings.embedding_dim
    if not 1 <= target <= 2000:
        print(f"EMBEDDING_DIM={target} 不受 HNSW 索引支持（需 1-2000）", file=sys.stderr)
        return 1
    with engine.begin() as conn:
        now = current_dim(conn)
        print(f"数据库当前维度：{now}；.env 目标维度：{target}")
        if now == target:
            print("维度一致，无需处理。若只是更换了同维度的模型，请在文档页对文档“重新索引”。")
            return 0
        if not args.yes:
            print("将删除所有文本块并重建向量列。确认请加 --yes 重新运行。", file=sys.stderr)
            return 1
        conn.execute(text("DELETE FROM document_chunks"))
        conn.execute(text("DROP INDEX IF EXISTS ix_document_chunks_embedding_hnsw"))
        conn.execute(text(f"ALTER TABLE document_chunks ALTER COLUMN embedding TYPE vector({int(target)})"))
        conn.execute(text("CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
                          "USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"))
        conn.execute(text("UPDATE documents SET status = 'pending', chunk_count = 0, error_message = NULL"))
    print("完成。请重启后端以重新索引全部文档。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
