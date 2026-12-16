"""系统健康检查：汇总各依赖服务的状态，供设置页「运行状态」展示。

检查项：后端 API、数据库、pgvector 扩展、OCR 引擎、向量化服务、对话模型服务、
文件存储、旧版 Office 转换（LibreOffice）。

对远程服务的探测（Embedding / LLM）会缓存一段时间，避免每次打开设置页都重复请求；
前端「重新检测」按钮可通过 refresh=true 强制刷新。
"""
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timezone

from sqlalchemy import text

from app.ai.llm.base import LLMError
from app.core.config import settings
from app.db import SessionLocal, engine

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="health-probe")
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, dict]] = {}

_EMBEDDING_TTL = 120.0
_LLM_TTL = 300.0


def _format_bytes(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def _check_database() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            version = conn.execute(text("SHOW server_version")).scalar()
        return {"status": "ok", "detail": f"PostgreSQL {version} 已连接" if version else "已连接"}
    except Exception as exc:  # noqa: BLE001  数据库不可用时必须返回状态而不是抛错
        return {"status": "down", "detail": f"连接失败：{type(exc).__name__}"}


def _check_pgvector() -> dict:
    try:
        with engine.connect() as conn:
            row = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).first()
        if row is None:
            return {"status": "down", "detail": "未安装或未启用 vector 扩展"}
        return {"status": "ok", "detail": f"pgvector {row[0]} 已启用"}
    except Exception:  # noqa: BLE001
        return {"status": "down", "detail": "数据库不可用，无法检查"}


def _check_ocr() -> dict:
    if not settings.ocr_enabled:
        return {"status": "warn", "detail": "已在配置中关闭（OCR_ENABLED=false）"}
    try:
        from app.ai.ocr import OcrUnavailable, get_engine

        get_engine()
        return {"status": "ok", "detail": "RapidOCR 本地引擎可用"}
    except OcrUnavailable as exc:
        return {"status": "down", "detail": str(exc)[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "detail": f"OCR 引擎初始化失败：{type(exc).__name__}"}


def _probe_embedding() -> dict:
    provider_name = settings.embedding_provider.lower()
    label = f"{settings.embedding_provider} · {settings.embedding_model} · {settings.embedding_dim} 维"
    if provider_name == "hash":
        return {"status": "warn", "detail": f"{label}（hash 演示模式，无语义检索能力）"}
    started = time.perf_counter()
    try:
        from app.ai.embeddings import get_embedding_provider

        vector = get_embedding_provider().embed_query("健康检查")
        return {
            "status": "ok",
            "detail": f"{label} · 实测返回 {len(vector)} 维",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    except Exception as exc:  # noqa: BLE001  EmbeddingError 的 message 本身就是面向用户的提示
        message = str(exc)[:200] or type(exc).__name__
        return {"status": "down", "detail": message}


def _probe_llm() -> dict:
    try:
        from app.ai.llm.factory import resolve_provider

        with SessionLocal() as db:
            provider, _, _ = resolve_provider(db)
    except LLMError as exc:
        return {"status": "down", "detail": str(exc)[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "detail": f"读取模型配置失败：{type(exc).__name__}"}

    name = provider.display_name
    if provider.name == "fake":
        return {"status": "warn", "detail": f"{name}（演示模式，不调用大模型）"}
    started = time.perf_counter()
    try:
        provider.chat([{"role": "user", "content": "ping"}], temperature=0, max_tokens=8)
        return {
            "status": "ok",
            "detail": f"{name} · 调用正常",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    except LLMError as exc:
        return {"status": "down", "detail": str(exc)[:200]}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "detail": f"{type(exc).__name__}: {str(exc)[:160]}"}


def _check_storage() -> dict:
    root = settings.upload_path
    probe = None
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".health-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
        disk = shutil.disk_usage(root)
        return {"status": "ok", "detail": f"上传目录可写 · 磁盘剩余 {_format_bytes(disk.free)}"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "detail": f"上传目录不可写：{type(exc).__name__}"}
    finally:
        if probe is not None:
            try:
                probe.unlink(missing_ok=True)
            except OSError:
                pass


def _check_libreoffice() -> dict:
    try:
        from app.ai.parsers import _soffice

        exe = _soffice()
    except Exception:  # noqa: BLE001
        exe = None
    if exe:
        return {"status": "ok", "detail": "LibreOffice 可用，支持旧版 .doc/.xls/.ppt 转换"}
    return {"status": "warn", "detail": "未检测到 LibreOffice，旧版 .doc/.xls/.ppt 无法解析"}


def _probe_cached(key: str, fn, timeout: float, ttl: float, refresh: bool, allow_probe: bool = True) -> dict:
    now = time.monotonic()
    if not refresh:
        with _LOCK:
            hit = _CACHE.get(key)
            # 只读请求（GET）不触发远程探测：有缓存就用（即使已过期），没有就明确告知尚未检测
            if hit is not None and (now - hit[0] < ttl or not allow_probe):
                return dict(hit[1])
        if not allow_probe:
            return {"status": "warn", "detail": "尚未检测，请点击「重新检测」"}
    future = _EXECUTOR.submit(fn)
    try:
        result = future.result(timeout=timeout)
    except FutureTimeout:
        result = {"status": "warn", "detail": f"检测超时（超过 {int(timeout)} 秒）"}
    except Exception as exc:  # noqa: BLE001
        result = {"status": "down", "detail": f"检测异常：{type(exc).__name__}"}
    with _LOCK:
        _CACHE[key] = (time.monotonic(), dict(result))
    return result


def system_health(refresh: bool = False, allow_probe: bool = True) -> dict:
    """返回所有依赖服务的状态；overall 为 ok / degraded / error。

    allow_probe=False 时不做远程探测（不调用向量化与对话模型），供只读的 GET 使用。
    """
    services: list[dict] = [
        {"key": "backend", "name": "后端 API", "status": "ok", "detail": "服务正常"},
        {"key": "database", "name": "数据库", **_check_database()},
        {"key": "pgvector", "name": "pgvector 扩展", **_check_pgvector()},
        {"key": "ocr", "name": "OCR 识别引擎", **_check_ocr()},
        {
            "key": "embedding",
            "name": "向量化服务",
            **_probe_cached("embedding", _probe_embedding, timeout=10.0, ttl=_EMBEDDING_TTL,
                            refresh=refresh, allow_probe=allow_probe),
        },
        {
            "key": "llm",
            "name": "对话模型",
            **_probe_cached("llm", _probe_llm, timeout=15.0, ttl=_LLM_TTL,
                            refresh=refresh, allow_probe=allow_probe),
        },
        {"key": "storage", "name": "文件存储", **_check_storage()},
        {"key": "libreoffice", "name": "旧版 Office 转换", **_check_libreoffice()},
    ]
    if any(item["status"] == "down" for item in services):
        overall = "error"
    elif any(item["status"] == "warn" for item in services):
        overall = "degraded"
    else:
        overall = "ok"
    return {
        "overall": overall,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": services,
    }
