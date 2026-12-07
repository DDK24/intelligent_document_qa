from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.ratelimit import FailureLimiter
from app.core.security import create_access_token, hash_password, verify_password
from app.db import get_db
from app.models.user import User
from app.schemas.auth import ChangePasswordIn, LoginIn, RegisterIn, TokenOut, UserOut
from app.services.audit import client_ip, log_action

router = APIRouter(prefix="/api/auth", tags=["auth"])

login_limiter = FailureLimiter(settings.login_max_failures, settings.login_lockout_seconds)

# 用于用户不存在时也执行一次哈希校验，降低通过响应时间枚举用户名的可能
_DUMMY_HASH = hash_password("dummy-password-for-timing-1")


def _find_user(db: Session, identifier: str) -> User | None:
    ident = identifier.strip()
    return db.scalar(
        select(User).where(or_(User.username == ident, User.email == ident.lower()))
    )


def _authenticate(db: Session, identifier: str, password: str, request: Request) -> TokenOut:
    key = f"{identifier.strip().lower()}|{client_ip(request)}"
    if login_limiter.blocked(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"登录失败次数过多，请 {login_limiter.retry_after(key)} 秒后重试",
        )
    user = _find_user(db, identifier)
    ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok or not user.is_active:
        login_limiter.record_failure(key)
        log_action(
            db, "login", username=identifier.strip()[:50], success=False,
            detail={"reason": "invalid_credentials_or_disabled"}, request=request,
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    login_limiter.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    log_action(db, "login", user=user, request=request)
    return TokenOut(access_token=create_access_token(str(user.id), user.token_version))


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="系统已关闭自助注册")
    if db.scalar(select(User.id).where(User.username == payload.username)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户名已存在")
    if payload.email and db.scalar(select(User.id).where(User.email == payload.email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="邮箱已被注册")
    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=hash_password(payload.password),
        role="user",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # 并发注册同名用户时由唯一索引兜底
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户名或邮箱已存在")
    db.refresh(user)
    log_action(db, "register", user=user, request=request)
    return user


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    return _authenticate(db, payload.username, payload.password, request)


@router.post("/token", response_model=TokenOut, include_in_schema=True)
def login_form(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """OAuth2 表单登录，仅用于 /docs 页面的 Authorize 按钮。"""
    return _authenticate(db, form.username, form.password, request)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """JWT 无状态：由客户端丢弃令牌。此接口记录审计日志。"""
    log_action(db, "logout", user=user, request=request)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.old_password, user.password_hash):
        log_action(db, "change_password", user=user, success=False, request=request)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原密码不正确")
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1  # 使所有旧令牌失效
    db.commit()
    log_action(db, "change_password", user=user, request=request)
