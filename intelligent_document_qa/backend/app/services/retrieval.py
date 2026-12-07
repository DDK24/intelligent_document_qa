"""检索：按用户与知识库范围做向量相似度检索（阶段五扩展混合检索）。"""
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedding_provider
from app.models.knowledge import Document, DocumentChunk, KnowledgeBase


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_number: int | None
    heading: str | None
    content: str
    score: float  # 余弦相似度，越大越相关


def vector_search(db: Session, user_id: uuid.UUID, kb_ids: list[uuid.UUID],
                  query: str, top_k: int) -> list[RetrievedChunk]:
    """权限条件（owner_id）直接写在 SQL 里：即使上层漏检，也不可能检索到他人的块。"""
    qvec = get_embedding_provider().embed_query(query)
    distance = DocumentChunk.embedding.cosine_distance(qvec)
    rows = db.execute(
        select(
            DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.content,
            DocumentChunk.page_number, DocumentChunk.meta, Document.filename,
            (1 - distance).label("score"),
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(KnowledgeBase.owner_id == user_id, KnowledgeBase.id.in_(kb_ids), Document.status == "completed")
        .order_by(distance)
        .limit(top_k)
    ).all()
    return [
        RetrievedChunk(r.id, r.document_id, r.filename, r.page_number, (r.meta or {}).get("heading"),
                       r.content, float(r.score))
        for r in rows
    ]


def retrieve(db: Session, user_id: uuid.UUID, kb_ids: list[uuid.UUID], query: str,
             top_k: int, threshold: float) -> list[RetrievedChunk]:
    results = vector_search(db, user_id, kb_ids, query, top_k)
    return [r for r in results if r.score >= threshold]
