"""上传文件的校验与落盘。原始文件名只用于展示，磁盘文件名由系统生成。"""
import hashlib
import re
import shutil
import uuid
from pathlib import Path

from app.core.config import settings

ALLOWED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    # Word
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    # Excel
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    # PowerPoint
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    # 文本
    ".txt": "text/plain",
    ".log": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".html": "text/html",
    ".htm": "text/html",
    # 图片（走 OCR）
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".webp": "image/webp",
}

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # .doc/.xls/.ppt 的 OLE 复合文档头
_OOXML_EXTS = (".docx", ".xlsx", ".pptx")
_OLE_EXTS = (".doc", ".xls", ".ppt")
_TEXT_EXTS = (".txt", ".log", ".md", ".csv", ".json", ".html", ".htm")
_IMAGE_MAGIC = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".bmp": (b"BM",),
    ".tif": (b"II*\x00", b"MM\x00*"),
    ".tiff": (b"II*\x00", b"MM\x00*"),
    ".webp": (b"RIFF",),
}
_CHUNK = 1024 * 1024
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class UploadRejected(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def sanitize_filename(name: str | None) -> str:
    """只保留文件名部分，去除路径、控制字符，限制长度。"""
    base = (name or "").replace("\\", "/").split("/")[-1]
    base = _CONTROL.sub("", base).strip().strip(".")
    if not base:
        base = "unnamed"
    if len(base) > 255:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: 250 - len(ext)] + dot + ext) if dot else base[:255]
    return base


def get_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def check_magic(path: Path, ext: str) -> None:
    """用文件头做基础真伪校验（不依赖客户端声明的类型）。"""
    with path.open("rb") as f:
        head = f.read(4096)
    if ext == ".pdf" and not head.lstrip().startswith(b"%PDF"):
        raise UploadRejected(400, "文件内容不是有效的 PDF")
    if ext in _OOXML_EXTS and not head.startswith(b"PK\x03\x04"):
        raise UploadRejected(400, f"文件内容不是有效的 {ext[1:].upper()}")
    if ext in _OLE_EXTS and not head.startswith(_OLE_MAGIC):
        raise UploadRejected(400, f"文件内容不是有效的旧版 Office 文件（{ext}）")
    if ext in _IMAGE_MAGIC and not any(head.startswith(m) for m in _IMAGE_MAGIC[ext]):
        raise UploadRejected(400, f"文件内容不是有效的图片（{ext}）")
    if ext in _TEXT_EXTS and b"\x00" in head:
        raise UploadRejected(400, "文本文件包含二进制内容")


def storage_root() -> Path:
    root = settings.upload_path
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_stored_path(relative: str) -> Path:
    """相对路径 -> 绝对路径，并确保仍在上传根目录内（防路径穿越）。"""
    root = storage_root().resolve()
    path = (root / relative).resolve()
    if root != path and root not in path.parents:
        raise ValueError("非法的文件路径")
    return path


def save_upload(fileobj, user_id: uuid.UUID, kb_id: uuid.UUID, ext: str) -> tuple[str, int, str]:
    """流式写入磁盘，边写边计算大小与 sha256，超限立即中止。

    返回 (相对路径, 字节数, sha256)。
    """
    max_bytes = int(settings.max_upload_mb * 1024 * 1024)
    relative = f"{user_id}/{kb_id}/{uuid.uuid4().hex}{ext}"
    target = resolve_stored_path(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    sha = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as out:
            while True:
                block = fileobj.read(_CHUNK)
                if not block:
                    break
                size += len(block)
                if size > max_bytes:
                    raise UploadRejected(413, f"文件超过大小限制（{settings.max_upload_mb} MB）")
                sha.update(block)
                out.write(block)
        if size == 0:
            raise UploadRejected(400, "文件为空")
        check_magic(target, ext)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return relative, size, sha.hexdigest()


def delete_stored_file(relative: str) -> None:
    try:
        resolve_stored_path(relative).unlink(missing_ok=True)
    except (OSError, ValueError):
        pass  # 文件清理失败不影响数据库一致性；孤儿文件可由运维清理


def delete_kb_directory(user_id: uuid.UUID, kb_id: uuid.UUID) -> None:
    try:
        shutil.rmtree(resolve_stored_path(f"{user_id}/{kb_id}"), ignore_errors=True)
    except ValueError:
        pass
