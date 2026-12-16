"""统计：全部来自真实数据库记录聚合，不使用任何固定数字。"""
import datetime as dt
import uuid

from sqlalchemy import Float, bindparam, cast, func, literal_column, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chat import Conversation, Message, MessageFeedback
from app.models.knowledge import Document, DocumentChunk, KnowledgeBase
from app.models.system import OperationLog
from app.models.user import User

DAYS = 7


def _stats_tz(db: Session) -> str:
    """校验配置的时区名是否被数据库识别，不可用时回退到 UTC。"""
    name = settings.stats_timezone
    try:
        if db.scalar(text("SELECT 1 FROM pg_timezone_names WHERE name = :tz LIMIT 1"), {"tz": name}):
            return name
    except Exception:  # noqa: BLE001  视图不可用等情况下回退
        pass
    return "UTC"


def _daily_series(db: Session, stmt_builder) -> list[dict]:
    """最近 DAYS 天（含今天）每天的计数，缺失的日期补 0。

    日期切分与「今天」的判定都交给数据库按配置时区换算。早期实现用 date_trunc
    （按会话时区截断）后再转 UTC，跨时区会把当天数据算到前一天。
    时区参数使用同名绑定参数，保证 SELECT 与 GROUP BY 中是同一个表达式。
    """
    tz = bindparam("stats_tz", _stats_tz(db))
    today = db.scalar(select(func.date_trunc(literal_column("'day'"), func.timezone(tz, func.now())))).date()
    start = today - dt.timedelta(days=DAYS - 1)
    day = func.date_trunc(literal_column("'day'"), func.timezone(tz, stmt_builder.created_at))
    start_dt = dt.datetime.combine(start, dt.time.min)  # 交给数据库按该时区解释为绝对时刻
    rows = db.execute(
        select(day.label("d"), func.count().label("n"))
        .where(stmt_builder.created_at >= func.timezone(tz, start_dt), *stmt_builder.where)
        .group_by(day).order_by(day)
    ).all()
    counts = {r.d.date(): r.n for r in rows}
    return [{"date": (start + dt.timedelta(days=i)).isoformat(),
             "count": counts.get(start + dt.timedelta(days=i), 0)} for i in range(DAYS)]


class _Src:
    def __init__(self, created_at, where):
        self.created_at, self.where = created_at, where


def user_stats(db: Session, user_id: uuid.UUID) -> dict:
    kb_count = db.scalar(select(func.count(KnowledgeBase.id)).where(KnowledgeBase.owner_id == user_id)) or 0
    doc_count = db.scalar(
        select(func.count(Document.id)).join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)
        .where(KnowledgeBase.owner_id == user_id)) or 0
    qa_where = [Message.role == "assistant"]
    qa_count = db.scalar(
        select(func.count(Message.id)).join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, *qa_where)) or 0
    conv_count = db.scalar(select(func.count(Conversation.id)).where(Conversation.user_id == user_id)) or 0
    return {"knowledge_bases": kb_count, "documents": doc_count, "qa_count": qa_count, "conversations": conv_count}


def _latency(db: Session, key: str) -> dict:
    value = cast(Message.meta[key].astext, Float)
    row = db.execute(
        select(
            func.count(value), func.avg(value),
            func.percentile_cont(literal_column("0.5")).within_group(value),
            func.percentile_cont(literal_column("0.95")).within_group(value),
        ).where(Message.role == "assistant", Message.status == "ok", Message.meta[key].astext.isnot(None))
    ).one()
    n, avg, p50, p95 = row
    return {"samples": int(n), "avg_ms": None if avg is None else round(float(avg), 1),
            "p50_ms": None if p50 is None else round(float(p50), 1),
            "p95_ms": None if p95 is None else round(float(p95), 1)}


def admin_stats(db: Session) -> dict:
    status_rows = dict(db.execute(select(Document.status, func.count(Document.id)).group_by(Document.status)).all())
    completed, failed = status_rows.get("completed", 0), status_rows.get("failed", 0)
    finished = completed + failed
    assistant = [Message.role == "assistant"]
    feedback = dict(db.execute(select(MessageFeedback.rating, func.count()).group_by(MessageFeedback.rating)).all())
    errors = db.execute(
        select(OperationLog.created_at, OperationLog.action, OperationLog.detail)
        .where(OperationLog.action.in_(("llm_error", "document_process")), OperationLog.success.is_(False))
        .order_by(OperationLog.created_at.desc()).limit(5)
    ).all()
    return {
        "users": {"total": db.scalar(select(func.count(User.id))) or 0,
                  "active": db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0,
                  "admins": db.scalar(select(func.count(User.id)).where(User.role == "admin")) or 0},
        "knowledge_bases": db.scalar(select(func.count(KnowledgeBase.id))) or 0,
        "documents": {"total": sum(status_rows.values()), "by_status": status_rows,
                      "parse_success_rate": None if finished == 0 else round(completed / finished, 4)},
        "chunks": db.scalar(select(func.count(DocumentChunk.id))) or 0,
        "conversations": db.scalar(select(func.count(Conversation.id))) or 0,
        "qa": {
            "total": db.scalar(select(func.count(Message.id)).where(*assistant)) or 0,
            "errors": db.scalar(select(func.count(Message.id)).where(*assistant, Message.status == "error")) or 0,
            "per_day": _daily_series(db, _Src(Message.created_at, assistant)),
            "latency_total": _latency(db, "total_ms"),
            "latency_retrieval": _latency(db, "retrieval_ms"),
            "latency_llm": _latency(db, "llm_ms"),
            "latency_first_token": _latency(db, "first_token_ms"),
        },
        "feedback": {"up": feedback.get(1, 0), "down": feedback.get(-1, 0)},
        "recent_errors": [{"time": r.created_at.isoformat(), "action": r.action, "detail": r.detail} for r in errors],
    }
