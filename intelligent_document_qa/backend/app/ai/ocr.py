"""OCR：把图片或扫描版 PDF 的页面识别成文本。

使用 RapidOCR（PaddleOCR 模型转 ONNX）在本地离线推理，不需要任何外部服务；
引擎首次调用时加载，之后常驻进程（模型约 15MB，CPU 即可）。
未安装依赖时抛出 OcrUnavailable，由上层转成用户可读的错误提示。
"""
import io
import logging
import threading

logger = logging.getLogger("app.ocr")

_engine = None
_lock = threading.Lock()


class OcrUnavailable(Exception):
    """OCR 依赖缺失或引擎初始化失败，message 面向用户展示。"""


def get_engine():
    """惰性创建并复用 OCR 引擎（单例）。"""
    global _engine
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as exc:
                raise OcrUnavailable(
                    "未安装 OCR 依赖，请在 backend 目录执行：pip install rapidocr-onnxruntime"
                ) from exc
            try:
                _engine = RapidOCR()
            except Exception as exc:  # noqa: BLE001  模型文件损坏等情况
                raise OcrUnavailable(f"OCR 引擎初始化失败：{type(exc).__name__}: {exc}") from exc
    return _engine


def ocr_image_bytes(data: bytes) -> tuple[str, float | None]:
    """识别一张图片，返回 (按阅读顺序用换行拼接的文本, 平均置信度)。

    置信度保留 4 位小数；无可用结果时返回 ("", None)。
    """
    import numpy as np
    from PIL import Image

    engine = get_engine()
    with Image.open(io.BytesIO(data)) as raw:
        image = np.array(raw.convert("RGB"))
    result, _ = engine(image)
    if not result:
        return "", None

    lines: list[str] = []
    scores: list[float] = []
    for item in result:
        # item 结构：[四点坐标, 文本, 置信度]
        try:
            text = str(item[1]).strip()
        except (IndexError, TypeError):
            continue
        if not text:
            continue
        lines.append(text)
        try:
            scores.append(float(item[2]))
        except (IndexError, TypeError, ValueError):
            pass
    if not lines:
        return "", None
    average = round(sum(scores) / len(scores), 4) if scores else None
    return "\n".join(lines), average


def ocr_pdf_page(pdf, page_index: int, dpi: int = 200) -> tuple[str, float | None]:
    """把 PDF 的某一页渲染成位图后做 OCR（page_index 从 0 开始）。"""
    page = pdf[page_index]
    pixmap = page.get_pixmap(dpi=dpi, colorspace=None)
    return ocr_image_bytes(pixmap.tobytes("png"))


def is_available() -> bool:
    """探测 OCR 是否可用，供 /api/admin/system 之类的健康检查使用。"""
    try:
        get_engine()
        return True
    except OcrUnavailable:
        return False
    except Exception:  # noqa: BLE001
        return False
