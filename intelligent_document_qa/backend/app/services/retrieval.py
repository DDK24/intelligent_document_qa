"""检索：向量 / 关键词 / 混合（RRF 融合），可选重排序。所有查询都在 SQL 中带上 owner 条件。"""
import uuid
from dataclasses import dataclass, replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings import get_embedding_provider
from app.ai.fusion import rrf_fuse
from app.ai.rerank import get_reranker
from app.ai.tokenize import coverage, effective_terms, query_terms, to_tsquery_string
from app.core.config import settings
from app.models.knowledge import Document, DocumentChunk, KnowledgeBase

MODES = ("vector", "keyword", "hybrid")


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_number: int | None
    heading: str | None
    content: str
    score: float                       # 展示用：有向量相似度时用它，否则用关键词覆盖率
    vector_score: float | None = None  # 余弦相似度
    keyword_score: float | None = None  # 查询词覆盖率


def _scoped(stmt, user_id: uuid.UUID, kb_ids: list[uuid.UUID]):
    return (
        stmt.join(Document, Document.id == DocumentChunk.document_id)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(KnowledgeBase.owner_id == user_id, KnowledgeBase.id.in_(kb_ids), Document.status == "completed")
    )


_COLUMNS = (DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.content,
            DocumentChunk.page_number, DocumentChunk.meta, Document.filename)


def _row_to_chunk(r, score: float, **kw) -> RetrievedChunk:
    return RetrievedChunk(r.id, r.document_id, r.filename, r.page_number, (r.meta or {}).get("heading"),
                          r.content, score, **kw)


def vector_search(db: Session, user_id: uuid.UUID, kb_ids: list[uuid.UUID],
                  query: str, top_k: int) -> list[RetrievedChunk]:
    qvec = get_embedding_provider().embed_query(query)
    distance = DocumentChunk.embedding.cosine_distance(qvec)
    rows = db.execute(
        _scoped(select(*_COLUMNS, (1 - distance).label("score")), user_id, kb_ids).order_by(distance).limit(top_k)
    ).all()
    return [_row_to_chunk(r, float(r.score), vector_score=float(r.score)) for r in rows]


def keyword_search(db: Session, user_id: uuid.UUID, kb_ids: list[uuid.UUID],
                   query: str, top_k: int) -> list[RetrievedChunk]:
    """全文检索候选 + 查询词覆盖率过滤。覆盖率低于阈值的结果多半只是撞上了常见字词。

    覆盖率在「文件名 + 正文」上计算，并只统计有效词元（剔除跨词二元组噪声），
    否则指代文件名的问题（如「我的专利」）与短查询都会被阈值误杀。
    """
    terms = query_terms(query)
    if not terms:
        return []
    scored = effective_terms(terms)
    tsq = func.to_tsquery("simple", to_tsquery_string(terms))
    rank = func.ts_rank_cd(DocumentChunk.search_tsv, tsq)
    rows = db.execute(
        _scoped(select(*_COLUMNS, rank.label("rank")), user_id, kb_ids)
        .where(DocumentChunk.search_tsv.op("@@")(tsq))
        .order_by(rank.desc())
        .limit(top_k)
    ).all()
    results = []
    for r in rows:
        cov = coverage(scored, f"{r.filename}\n{r.content}")
        if cov >= settings.keyword_min_coverage:
            results.append(_row_to_chunk(r, cov, keyword_score=cov))
    return results


def _hybrid(db, user_id, kb_ids, query, candidates, threshold) -> list[RetrievedChunk]:
    vec = vector_search(db, user_id, kb_ids, query, candidates)
    kw = keyword_search(db, user_id, kb_ids, query, candidates)
    vec_by_id = {r.chunk_id: r for r in vec}
    kw_by_id = {r.chunk_id: r for r in kw}
    passed_vec = [r.chunk_id for r in vec if r.score >= threshold]
    fused = rrf_fuse([passed_vec, [r.chunk_id for r in kw]], settings.rrf_k)
    results: list[RetrievedChunk] = []
    for chunk_id, _ in fused:
        base = vec_by_id.get(chunk_id) or kw_by_id[chunk_id]
        v = vec_by_id[chunk_id].vector_score if chunk_id in vec_by_id else None
        k = kw_by_id[chunk_id].keyword_score if chunk_id in kw_by_id else None
        results.append(replace(base, vector_score=v, keyword_score=k, score=v if v is not None else (k or 0.0)))
    return results


def retrieve(db: Session, user_id: uuid.UUID, kb_ids: list[uuid.UUID], query: str,
             top_k: int, threshold: float, mode: str | None = None) -> list[RetrievedChunk]:
    mode = (mode or settings.retrieval_mode).lower()
    if mode not in MODES:
        raise ValueError(f"未知检索模式：{mode}")
    reranker = get_reranker()
    pool = max(top_k, settings.hybrid_candidates) if (reranker or mode == "hybrid") else top_k

    if mode == "vector":
        results = [r for r in vector_search(db, user_id, kb_ids, query, pool) if r.score >= threshold]
    elif mode == "keyword":
        results = keyword_search(db, user_id, kb_ids, query, pool)  # 阈值不适用于关键词模式
    else:
        results = _hybrid(db, user_id, kb_ids, query, settings.hybrid_candidates, threshold)

    if reranker and results:
        scores = reranker.scores(query, [r.content for r in results])
        results = [r for r, _ in sorted(zip(results, scores), key=lambda p: p[1], reverse=True)]
    return results[:top_k]
