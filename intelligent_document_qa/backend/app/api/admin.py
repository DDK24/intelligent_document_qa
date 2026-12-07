import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.security import hash_password
from app.db import get_db
from app.models.user import User
from app.schemas.auth import UserOut, validate_password_strength
from app.services.audit import log_action

router = APIRouter(prefix="/api/admin", tags=["admin"])


class UserPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    new_password: str | None = None


class UserPage(BaseModel):
    total: int
    items: list[UserOut]


@router.get("/users", response_model=UserPage)
def list_users(
    q: str | None = Query(None, max_length=50),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.username.ilike(like), User.email.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return UserPage(total=total, items=list(items))


@router.patch("/users/{user_id}", response_model=UserOut)
def patch_user(
    user_id: uuid.UUID,
    payload: UserPatch,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if target.id == admin.id and (
        payload.is_active is False or (payload.role is not None and payload.role != "admin")
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="不能禁用自己或取消自己的管理员身份")
    changed: dict = {}
    if payload.role is not None:
        if payload.role not in ("user", "admin"):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="角色只能是 user 或 admin")
        target.role = payload.role
        changed["role"] = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active
        changed["is_active"] = payload.is_active
        if not payload.is_active:
            target.token_version += 1
    if payload.new_password is not None:
        try:
            validate_password_strength(payload.new_password)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
        target.password_hash = hash_password(payload.new_password)
        target.token_version += 1
        changed["password"] = "reset"
    db.commit()
    db.refresh(target)
    log_action(db, "admin_update_user", user=admin, resource_type="user",
               resource_id=str(target.id), detail=changed, request=request)
    return target
