"""文档入库流水线：解析 -> 清洗 -> 分块 -> 向量化 -> 写入。

在独立线程池中执行，使用自己的数据库会话；失败时文档置为 failed 并清除半成品分块。
"""
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select, update

from app.ai.chunking import chunk_segments
from app.ai.cleaning import clean_document
from app.ai.embeddings import EmbeddingError, get_embedding_provider
from app.ai.parsers import ParseError, parse_file
from app.ai.tokenize import search_text_for
from app.core.config import settings
from app.db import SessionLocal
from app.models.knowledge import Document, DocumentChunk
from app.services.audit import log_action
from app.services.storage import resolve_stored_path

logger = logging.getLogger("app.ingestion")

_executor: ThreadPoolExecutor | None = None


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max(1, settings.ingest_workers), thread_name_prefix="ingest")
    return _executor


def submit_document(document_id: uuid.UUID) -> None:
    if settings.ingest_inline:
        process_document(document_id)
    else:
        _get_executor().submit(process_document, document_id)


def _user_message(exc: Exception) -> str:
    if isinstance(exc, (ParseError, EmbeddingError)):
        return str(exc)
    return f"处理失败：{type(exc).__name__}: {exc}"


def process_document(document_id: uuid.UUID) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        doc.status = "processing"
        doc.error_message = None
        db.commit()

        try:
            path: Path = resolve_stored_path(doc.file_path)
            if not path.exists():
                raise ParseError("原始文件已丢失，请删除后重新上传")
            ext = Path(doc.filename).suffix.lower()

            parsed = clean_document(parse_file(path, ext))
            chunks = chunk_segments(parsed.segments, settings.chunk_size, settings.chunk_overlap)
            if not chunks:
                raise ParseError("清洗后没有可用的文本内容")
            vectors = get_embedding_provider().embed_documents([c.content for c in chunks])

            # 全部向量化成功后，在同一事务内替换旧分块，失败则整体回滚
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
            for start in range(0, len(chunks), 500):
                db.add_all(
                    DocumentChunk(
                        document_id=doc.id,
                        chunk_index=c.index,
                        content=c.content,
                        char_count=len(c.content),
                        page_number=c.page_number,
                        meta={"page_end": c.page_end, "heading": c.heading,
                              "source": "ocr" if c.ocr else "text",
                              "ocr_confidence": c.ocr_confidence},
                        embedding=vec,
                        # 文件名一并写入检索文本：用户常用文件名指代文档（「我的专利」「那份合同」）
                        search_text=search_text_for(f"{doc.filename}\n{c.content}"),
                    )
                    for c, vec in zip(chunks[start:start + 500], vectors[start:start + 500])
                )
                db.flush()
            doc.status = "completed"
            doc.chunk_count = len(chunks)
            doc.page_count = parsed.page_count
            doc.char_count = parsed.char_count
            doc.processed_at = datetime.now(timezone.utc)
            db.commit()
            logger.info("文档处理完成 %s：%d 个分块", doc.id, len(chunks))
        except Exception as exc:  # noqa: BLE001  任何失败都必须落到 failed 状态
            db.rollback()
            logger.warning("文档处理失败 %s：%s", document_id, exc, exc_info=not isinstance(exc, (ParseError, EmbeddingError)))
            message = _user_message(exc)[:1000]
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            db.execute(
                update(Document)
                .where(Document.id == document_id)
                .values(status="failed", error_message=message, chunk_count=0)
            )
            db.commit()
            log_action(db, "document_process", resource_type="document", resource_id=str(document_id),
                       success=False, detail={"error": message})


def recover_stuck_documents() -> int:
    """服务重启后：把中断的 processing 复位并重新提交所有 pending 文档。"""
    with SessionLocal() as db:
        db.execute(update(Document).where(Document.status == "processing").values(status="pending"))
        db.commit()
        ids = list(db.scalars(select(Document.id).where(Document.status == "pending").limit(1000)))
    for doc_id in ids:
        submit_document(doc_id)
    return len(ids)
