"""RAG 问答编排：检索 -> 提示词 -> 模型 -> 持久化。

核心是 chat_events() 生成器，流式与非流式接口共用它，产出事件：
meta / sources / token / done / error。使用独立的数据库会话（不依赖请求级会话，
避免流式响应期间会话已被框架关闭）。
"""
import logging
import time
import uuid
from typing import Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingError
from app.ai.llm.base import LLMError
from app.ai.llm.factory import resolve_provider
from app.ai.prompts import NO_EVIDENCE_ANSWER, build_messages
from app.core.config import settings
from app.db import SessionLocal
from app.models.chat import Conversation, Message, MessageSource
from app.services.audit import log_action
from app.services.retrieval import RetrievedChunk, retrieve

logger = logging.getLogger("app.rag")
SNIPPET_CHARS = 240


def _source_dict(rank: int, r: RetrievedChunk) -> dict:
    return {
        "rank": rank, "chunk_id": str(r.chunk_id), "document_id": str(r.document_id),
        "filename": r.filename, "page_number": r.page_number,
        "relevance_score": round(r.score, 4), "snippet": r.content[:SNIPPET_CHARS],
    }


def _load_history(db: Session, conv_id: uuid.UUID, exclude: uuid.UUID) -> list[dict]:
    rows = db.execute(
        select(Message.role, Message.content)
        .where(Message.conversation_id == conv_id, Message.id != exclude, Message.status == "ok")
        .order_by(Message.created_at.desc())
        .limit(settings.history_turns * 2)
    ).all()
    return [{"role": r.role, "content": r.content} for r in reversed(rows)]


def _retrieval_query(question: str, history: list[dict]) -> str:
    """简单的指代补全：追问很短时，把上一轮用户问题拼进检索语句。"""
    if len(question) < 15:
        for item in reversed(history):
            if item["role"] == "user":
                return f"{item['content']} {question}"
    return question


def _save_assistant(db: Session, conv_id: uuid.UUID, content: str, status: str,
                    model_name: str | None, sources: list[dict], meta: dict) -> uuid.UUID:
    msg = Message(conversation_id=conv_id, role="assistant", content=content, status=status,
                  model_name=model_name, meta=meta)
    db.add(msg)
    db.flush()
    for s in sources:
        db.add(MessageSource(
            message_id=msg.id, chunk_id=uuid.UUID(s["chunk_id"]), document_id=uuid.UUID(s["document_id"]),
            rank=s["rank"], relevance_score=s["relevance_score"], filename=s["filename"],
            page_number=s["page_number"], snippet=s["snippet"],
        ))
    db.execute(Conversation.__table__.update().where(Conversation.id == conv_id).values(updated_at=func.now()))
    db.commit()
    return msg.id


def chat_events(user_id: uuid.UUID, kb_id: uuid.UUID, question: str,
                conversation_id: uuid.UUID | None, top_k: int | None,
                threshold: float | None, mode: str | None = None) -> Iterator[dict]:
    top_k = top_k or settings.retrieval_top_k
    threshold = settings.similarity_threshold if threshold is None else threshold
    started = time.perf_counter()
    meta: dict = {"top_k": top_k, "threshold": threshold, "mode": mode or settings.retrieval_mode}

    with SessionLocal() as db:
        conv = db.get(Conversation, conversation_id) if conversation_id else None
        if conv is None or conv.user_id != user_id:
            conv = Conversation(user_id=user_id, knowledge_base_id=kb_id, title=question[:30])
            db.add(conv)
            db.flush()
        user_msg = Message(conversation_id=conv.id, role="user", content=question)
        db.add(user_msg)
        db.commit()
        conv_id, user_msg_id = conv.id, user_msg.id
        yield {"event": "meta", "data": {"conversation_id": str(conv_id), "user_message_id": str(user_msg_id)}}

        def fail(message: str, partial: str = "", model_name: str | None = None) -> dict:
            meta["total_ms"] = int((time.perf_counter() - started) * 1000)
            _save_assistant(db, conv_id, partial or message, "error", model_name, [], meta)
            log_action(db, "llm_error", user_id=user_id, success=False, resource_type="conversation",
                       resource_id=str(conv_id), detail={"error": message[:300]})
            return {"event": "error", "data": {"message": message}}

        try:
            history = _load_history(db, conv_id, exclude=user_msg_id)

            t = time.perf_counter()
            try:
                hits = retrieve(db, user_id, [kb_id], _retrieval_query(question, history), top_k, threshold, mode)
            except EmbeddingError as exc:
                yield fail(f"检索失败：{exc}")
                return
            meta["retrieval_ms"] = int((time.perf_counter() - t) * 1000)

            sources = [_source_dict(i, r) for i, r in enumerate(hits, start=1)]
            yield {"event": "sources", "data": {"sources": sources}}

            if not hits:
                meta.update(total_ms=int((time.perf_counter() - started) * 1000), sources_count=0)
                msg_id = _save_assistant(db, conv_id, NO_EVIDENCE_ANSWER, "ok", None, [], meta)
                yield {"event": "token", "data": {"text": NO_EVIDENCE_ANSWER}}
                yield {"event": "done", "data": {"message_id": str(msg_id), "model": None, "timings": meta}}
                return

            try:
                provider, temperature, max_tokens = resolve_provider(db)
            except LLMError as exc:
                yield fail(str(exc))
                return
            messages, used = build_messages(question, history, [
                {"filename": r.filename, "page_number": r.page_number, "content": r.content} for r in hits
            ], settings.max_context_chars)
            sources = sources[:used]  # 只记录实际放进提示词的来源，保证 [编号] 与展示一致
            model_name = provider.display_name

            parts: list[str] = []
            t = time.perf_counter()
            try:
                for piece in provider.stream_chat(messages, temperature, max_tokens):
                    if not parts:
                        meta["first_token_ms"] = int((time.perf_counter() - t) * 1000)
                    parts.append(piece)
                    yield {"event": "token", "data": {"text": piece}}
            except LLMError as exc:
                meta["llm_ms"] = int((time.perf_counter() - t) * 1000)
                yield fail(str(exc), "".join(parts), model_name)
                return
            except GeneratorExit:  # 客户端中断（点击“停止”或断开）：保存已生成的部分
                meta["llm_ms"] = int((time.perf_counter() - t) * 1000)
                _save_assistant(db, conv_id, "".join(parts) or "（已停止）", "stopped", model_name, sources, meta)
                raise

            answer = "".join(parts).strip()
            if not answer:
                yield fail("模型没有返回内容", model_name=model_name)
                return
            meta.update(llm_ms=int((time.perf_counter() - t) * 1000),
                        total_ms=int((time.perf_counter() - started) * 1000), sources_count=len(sources))
            msg_id = _save_assistant(db, conv_id, answer, "ok", model_name, sources, meta)
            yield {"event": "done", "data": {"message_id": str(msg_id), "model": model_name, "timings": meta}}
        except GeneratorExit:
            raise
        except Exception as exc:  # noqa: BLE001  兜底：任何未预期错误都以 error 事件告知前端
            logger.exception("问答处理异常")
            db.rollback()
            yield fail(f"问答处理失败：{type(exc).__name__}")
