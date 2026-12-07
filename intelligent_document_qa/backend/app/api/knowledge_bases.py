import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_kb
from app.db import get_db
from app.models.knowledge import Document, KnowledgeBase
from app.models.user import User
from app.schemas.knowledge import KnowledgeBaseCreate, KnowledgeBaseOut, KnowledgeBaseUpdate
from app.services.audit import log_action
from app.services.storage import delete_kb_directory

router = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge-bases"])


def _counts(db: Session, kb_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not kb_ids:
        return {}
    rows = db.execute(
        select(
            Document.knowledge_base_id,
            func.count(Document.id),
            func.coalesce(func.sum(Document.chunk_count), 0),
        )
        .where(Document.knowledge_base_id.in_(kb_ids))
        .group_by(Document.knowledge_base_id)
    ).all()
    return {kb_id: (int(n_docs), int(n_chunks)) for kb_id, n_docs, n_chunks in rows}


def _out(kb: KnowledgeBase, counts: dict[uuid.UUID, tuple[int, int]]) -> KnowledgeBaseOut:
    n_docs, n_chunks = counts.get(kb.id, (0, 0))
    out = KnowledgeBaseOut.model_validate(kb)
    out.document_count = n_docs
    out.chunk_count = n_chunks
    return out


@router.post("", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
def create_kb(
    payload: KnowledgeBaseCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    kb = KnowledgeBase(owner_id=user.id, name=payload.name, description=payload.description)
    db.add(kb)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已存在同名知识库")
    db.refresh(kb)
    log_action(db, "kb_create", user=user, resource_type="knowledge_base",
               resource_id=str(kb.id), request=request)
    return _out(kb, {})


@router.get("", response_model=list[KnowledgeBaseOut])
def list_kbs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    kbs = db.scalars(
        select(KnowledgeBase)
        .where(KnowledgeBase.owner_id == user.id)
        .order_by(KnowledgeBase.created_at.desc())
    ).all()
    counts = _counts(db, [kb.id for kb in kbs])
    return [_out(kb, counts) for kb in kbs]


@router.get("/{kb_id}", response_model=KnowledgeBaseOut)
def get_kb(kb_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    kb = get_owned_kb(db, kb_id, user)
    return _out(kb, _counts(db, [kb.id]))


@router.put("/{kb_id}", response_model=KnowledgeBaseOut)
def update_kb(
    kb_id: uuid.UUID,
    payload: KnowledgeBaseUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    kb = get_owned_kb(db, kb_id, user)
    kb.name = payload.name
    kb.description = payload.description
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="已存在同名知识库")
    db.refresh(kb)
    log_action(db, "kb_update", user=user, resource_type="knowledge_base",
               resource_id=str(kb.id), request=request)
    return _out(kb, _counts(db, [kb.id]))


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_kb(
    kb_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    kb = get_owned_kb(db, kb_id, user)
    owner_id, kb_pk = kb.owner_id, kb.id
    # 先提交数据库删除（外键级联清理文档与分块），再清理磁盘文件
    db.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kb_pk))
    db.commit()
    delete_kb_directory(owner_id, kb_pk)
    log_action(db, "kb_delete", user=user, resource_type="knowledge_base",
               resource_id=str(kb_pk), request=request)
