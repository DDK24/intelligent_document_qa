import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db import get_db
from app.models.knowledge import KnowledgeBase
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="未登录或登录已过期",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    if not token:
        raise _unauthorized()
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(payload["sub"])
        token_version = int(payload.get("tv", 0))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise _unauthorized()
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != token_version:
        raise _unauthorized()
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user


def get_owned_kb(db: Session, kb_id: uuid.UUID, user: User) -> KnowledgeBase:
    """资源级权限：只返回属于当前用户的知识库。

    对“不存在”和“不属于你”统一返回 404，避免泄露他人资源是否存在。
    管理员同样不能读取他人的私有知识库内容。
    """
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None or kb.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="知识库不存在")
    return kb


def get_owned_document(db: Session, doc_id: uuid.UUID, user: User):
    """资源级权限：文档必须属于当前用户的知识库，否则统一 404。"""
    from app.models.knowledge import Document

    doc = db.scalar(
        select(Document)
        .join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(Document.id == doc_id, KnowledgeBase.owner_id == user.id)
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")
    return doc
