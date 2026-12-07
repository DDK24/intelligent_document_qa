import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ai.llm.factory import get_active_config
from app.api.deps import get_current_user, require_admin
from app.core.config import settings
from app.db import get_db
from app.models.system import OperationLog
from app.models.user import User
from app.services import stats as stats_service

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats/me")
def my_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return stats_service.user_stats(db, user.id)


@router.get("/admin/stats")
def admin_stats(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return stats_service.admin_stats(db)


@router.get("/admin/logs")
def admin_logs(
    action: str | None = Query(None, max_length=50),
    success: bool | None = None,
    username: str | None = Query(None, max_length=50),
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=200),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(OperationLog)
    if action:
        stmt = stmt.where(OperationLog.action == action)
    if success is not None:
        stmt = stmt.where(OperationLog.success.is_(success))
    if username:
        stmt = stmt.where(OperationLog.username.ilike(f"%{username.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(OperationLog.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [
        {"id": r.id, "time": r.created_at.isoformat(), "username": r.username, "action": r.action,
         "resource_type": r.resource_type, "resource_id": r.resource_id, "success": r.success,
         "detail": r.detail, "ip": r.ip} for r in rows]}


def _dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.exists() else 0


@router.get("/admin/system")
def system_info(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    version = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar()
    cfg = get_active_config(db)
    root = settings.upload_path
    disk = shutil.disk_usage(root if root.exists() else root.parent)
    return {
        "database": "connected",
        "pgvector_version": version,
        "upload_dir": str(root),
        "upload_bytes": _dir_size(root),
        "disk_free_bytes": disk.free,
        "embedding": {"provider": settings.embedding_provider, "model": settings.embedding_model,
                      "dim": settings.embedding_dim},
        "llm": {"source": "database" if cfg else "environment",
                "provider": cfg.provider if cfg else settings.llm_provider,
                "model": cfg.model_name if cfg else {"openai": settings.openai_model,
                                                     "ollama": settings.ollama_model}.get(settings.llm_provider)},
        "retrieval": {"mode": settings.retrieval_mode, "top_k": settings.retrieval_top_k,
                      "threshold": settings.similarity_threshold, "reranker": settings.reranker,
                      "chunk_size": settings.chunk_size, "chunk_overlap": settings.chunk_overlap},
        "app_env": settings.app_env,
    }
