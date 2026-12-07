import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_kb
from app.db import get_db
from app.models.knowledge import KnowledgeBase
from app.models.user import User
from app.schemas.knowledge import KnowledgeBaseCreate, KnowledgeBaseOut
from app.services.audit import log_action

router = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge-bases"])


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
    return kb


@router.get("", response_model=list[KnowledgeBaseOut])
def list_kbs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(KnowledgeBase)
        .where(KnowledgeBase.owner_id == user.id)
        .order_by(KnowledgeBase.created_at.desc())
    ).all()


@router.get("/{kb_id}", response_model=KnowledgeBaseOut)
def get_kb(kb_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_owned_kb(db, kb_id, user)
