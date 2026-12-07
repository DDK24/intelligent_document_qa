import logging
import uuid

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.system import OperationLog
from app.models.user import User

logger = logging.getLogger("app.audit")

_SENSITIVE = {"password", "new_password", "old_password", "api_key", "token", "secret"}


def _scrub(detail: dict | None) -> dict | None:
    if not detail:
        return None
    return {k: ("***" if k.lower() in _SENSITIVE else v) for k, v in detail.items()}


def client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host


def log_action(
    db: Session,
    action: str,
    *,
    user: User | None = None,
    username: str | None = None,
    user_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    success: bool = True,
    detail: dict | None = None,
    request: Request | None = None,
) -> None:
    """写入操作日志。日志失败不得影响主业务，因此独立提交并吞掉异常。"""
    try:
        db.add(
            OperationLog(
                user_id=user.id if user else user_id,
                username=(user.username if user else username),
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                success=success,
                detail=_scrub(detail),
                ip=client_ip(request),
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("写入操作日志失败: %s", action)
