import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_kb
from app.core.config import settings
from app.db import get_db
from app.models.chat import Conversation, Message, MessageFeedback, MessageSource
from app.models.user import User
from app.schemas.chat import (
    ChatRequest, ChatResponse, ConversationDetail, FeedbackIn, FeedbackOut, ConversationOut, ConversationRename, MessageOut,
    SearchHit, SearchRequest, SourceOut,
)
from app.services.rag import chat_events
from app.services.retrieval import retrieve

router = APIRouter(prefix="/api", tags=["chat"])


def _validate(db: Session, user: User, req: ChatRequest) -> None:
    kb = get_owned_kb(db, req.knowledge_base_id, user)
    if req.conversation_id is not None:
        conv = db.get(Conversation, req.conversation_id)
        if conv is None or conv.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
        if conv.knowledge_base_id != kb.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该会话属于另一个知识库")


def _sse(event: dict) -> str:
    return f"event: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate(db, user, req)
    user_id = user.id

    def gen():
        for event in chat_events(user_id, req.knowledge_base_id, req.question, req.conversation_id,
                                 req.top_k, req.threshold, req.mode):
            yield _sse(event)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _validate(db, user, req)
    conv_id = message_id = model = None
    tokens: list[str] = []
    sources: list[dict] = []
    timings: dict = {}
    for event in chat_events(user.id, req.knowledge_base_id, req.question, req.conversation_id,
                             req.top_k, req.threshold, req.mode):
        data = event["data"]
        if event["event"] == "meta":
            conv_id = data["conversation_id"]
        elif event["event"] == "sources":
            sources = data["sources"]
        elif event["event"] == "token":
            tokens.append(data["text"])
        elif event["event"] == "done":
            message_id, model, timings = data["message_id"], data["model"], data["timings"]
        elif event["event"] == "error":
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=data["message"])
    return ChatResponse(conversation_id=conv_id, message_id=message_id, answer="".join(tokens),
                        model=model, sources=[SourceOut(chunk_id=s["chunk_id"], document_id=s["document_id"],
                        rank=s["rank"], filename=s["filename"], page_number=s["page_number"],
                        relevance_score=s["relevance_score"], snippet=s["snippet"]) for s in sources],
                        timings=timings)


@router.post("/retrieval/search", response_model=list[SearchHit])
def search(req: SearchRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """仅检索不生成，用于调试与检索质量实验。"""
    kb = get_owned_kb(db, req.knowledge_base_id, user)
    threshold = settings.similarity_threshold if req.threshold is None else req.threshold
    from app.ai.embeddings import EmbeddingError

    try:
        hits = retrieve(db, user.id, [kb.id], req.query, req.top_k or settings.retrieval_top_k, threshold, req.mode)
    except EmbeddingError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    return [SearchHit(chunk_id=h.chunk_id, document_id=h.document_id, filename=h.filename,
                      page_number=h.page_number, heading=h.heading, score=round(h.score, 4),
                      vector_score=None if h.vector_score is None else round(h.vector_score, 4),
                      keyword_score=None if h.keyword_score is None else round(h.keyword_score, 4),
                      content=h.content)
            for h in hits]


def _owned_conversation(db: Session, conv_id: uuid.UUID, user: User) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return conv


@router.get("/conversations", response_model=list[ConversationOut])
def list_conversations(kb_id: uuid.UUID | None = Query(None), user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    stmt = select(Conversation).where(Conversation.user_id == user.id)
    if kb_id:
        stmt = stmt.where(Conversation.knowledge_base_id == kb_id)
    return db.scalars(stmt.order_by(Conversation.updated_at.desc()).limit(200)).all()


@router.get("/conversations/{conv_id}", response_model=ConversationDetail)
def get_conversation(conv_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conversation(db, conv_id, user)
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at)).all()
    by_msg: dict[uuid.UUID, list[MessageSource]] = {}
    if msgs:
        for s in db.scalars(select(MessageSource).where(MessageSource.message_id.in_([m.id for m in msgs]))
                            .order_by(MessageSource.rank)):
            by_msg.setdefault(s.message_id, []).append(s)
    return ConversationDetail(
        id=conv.id, knowledge_base_id=conv.knowledge_base_id, title=conv.title,
        created_at=conv.created_at, updated_at=conv.updated_at,
        messages=[MessageOut(id=m.id, role=m.role, content=m.content, status=m.status, model_name=m.model_name,
                             meta=m.meta, created_at=m.created_at,
                             sources=[SourceOut.model_validate(s) for s in by_msg.get(m.id, [])])
                  for m in msgs],
    )


@router.patch("/conversations/{conv_id}", response_model=ConversationOut)
def rename_conversation(conv_id: uuid.UUID, body: ConversationRename, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    conv = _owned_conversation(db, conv_id, user)
    conv.title = body.title
    db.commit()
    db.refresh(conv)
    return conv


@router.delete("/conversations/{conv_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conv_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conversation(db, conv_id, user)
    db.execute(delete(Conversation).where(Conversation.id == conv.id))
    db.commit()


@router.post("/messages/{message_id}/feedback", response_model=FeedbackOut)
def message_feedback(message_id: uuid.UUID, body: FeedbackIn, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """只能评价自己会话里的 AI 回答；重复提交会覆盖上一次评价。"""
    msg = db.scalar(
        select(Message).join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Conversation.user_id == user.id, Message.role == "assistant")
    )
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="消息不存在")
    fb = db.scalar(select(MessageFeedback).where(MessageFeedback.message_id == msg.id,
                                                 MessageFeedback.user_id == user.id))
    if fb is None:
        fb = MessageFeedback(message_id=msg.id, user_id=user.id, rating=body.rating, comment=body.comment)
        db.add(fb)
    else:
        fb.rating, fb.comment = body.rating, body.comment
    db.commit()
    return FeedbackOut(message_id=msg.id, rating=fb.rating, comment=fb.comment)
