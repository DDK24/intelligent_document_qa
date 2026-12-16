"""文档解析：PDF / Word / Excel / PPT / 纯文本 / Markdown / HTML / CSV / JSON / 图片(OCR)。

统一产出带位置信息的文本段（ParsedSegment）：
- PDF 按页产出，页码用于引用定位；
- Word/Excel/PPT 的标题、工作表名、页序号写入 heading/page；
- 扫描版 PDF 页面与图片走 OCR，并在段上标记 ocr=True 与平均置信度，
  最终会落到分块的 meta 里，便于区分“文字层”与“识别结果”。
"""
import csv
import hashlib
import html
import io
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings


class ParseError(Exception):
    """解析失败，message 面向用户展示。"""


@dataclass
class ParsedSegment:
    text: str
    page: int | None = None      # PDF 页码 / PPT 页序号 / 图片为 1（从 1 开始）
    heading: str | None = None   # DOCX/Markdown 的所属标题、Excel 工作表名
    ocr: bool = False            # 该段是否来自 OCR
    ocr_confidence: float | None = None


@dataclass
class ParsedDocument:
    kind: str                    # pdf / docx / xlsx / pptx / txt / md / html / csv / json / image
    segments: list[ParsedSegment] = field(default_factory=list)
    page_count: int | None = None
    ocr_pages: int = 0           # 做过 OCR 的页数/图片数

    @property
    def char_count(self) -> int:
        return sum(len(s.text) for s in self.segments)


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")

_SOFFICE_CANDIDATES = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/usr/bin/soffice",
    "/usr/bin/libreoffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
)


def parse_file(path: Path, ext: str) -> ParsedDocument:
    ext = ext.lower()
    try:
        if ext == ".pdf":
            doc = _parse_pdf(path)
        elif ext == ".docx":
            doc = _parse_docx(path)
        elif ext == ".doc":
            doc = _parse_legacy(path, ".docx", _parse_docx)
        elif ext == ".xlsx":
            doc = _parse_xlsx(path)
        elif ext == ".xls":
            doc = _parse_legacy(path, ".xlsx", _parse_xlsx)
        elif ext == ".pptx":
            doc = _parse_pptx(path)
        elif ext == ".ppt":
            doc = _parse_legacy(path, ".pptx", _parse_pptx)
        elif ext in (".txt", ".log"):
            doc = _parse_text(path, markdown=False)
        elif ext == ".md":
            doc = _parse_text(path, markdown=True)
        elif ext in (".html", ".htm"):
            doc = _parse_html(path)
        elif ext == ".csv":
            doc = _parse_csv(path)
        elif ext == ".json":
            doc = _parse_json(path)
        elif ext in IMAGE_EXTS:
            doc = _parse_image(path)
        else:
            raise ParseError(f"不支持的文件类型：{ext}")
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001  第三方库异常统一转成可读错误
        raise ParseError(f"文件解析失败：{type(exc).__name__}: {exc}") from exc

    if doc.char_count > settings.max_parsed_chars:
        raise ParseError(f"解析后的文本过长（{doc.char_count} 字符），超过上限 {settings.max_parsed_chars}")
    if not "".join(s.text for s in doc.segments).strip():
        if ext in IMAGE_EXTS:
            raise ParseError("OCR 未能从图片中识别出文字，请换一张清晰度更高的图片")
        if ext == ".pdf":
            raise ParseError("未能从 PDF 中提取到文本：可能是扫描件且 OCR 未识别出内容，请确认页面清晰度。")
        raise ParseError("文档内容为空")
    return doc


# ---------------------------------------------------------------- PDF（文字层 + 扫描页 OCR）
def _parse_pdf(path: Path) -> ParsedDocument:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        fitz = None

    if fitz is None:  # 极端情况下回退到 pypdf，此时不支持 OCR
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                if reader.decrypt("") == 0:
                    raise ParseError("PDF 已加密，无法解析")
            except ParseError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise ParseError("PDF 已加密，无法解析") from exc
        segments = [ParsedSegment(text=page.extract_text() or "", page=i)
                    for i, page in enumerate(reader.pages, start=1)]
        return ParsedDocument("pdf", segments, len(reader.pages))

    from app.ai.ocr import OcrUnavailable, ocr_pdf_page

    segments: list[ParsedSegment] = []
    ocr_pages = 0
    with fitz.open(str(path)) as pdf:
        if pdf.needs_pass:
            raise ParseError("PDF 已加密，无法解析")
        page_count = pdf.page_count
        for index in range(page_count):
            text = pdf[index].get_text("text") or ""
            ocr_used = False
            confidence = None
            if settings.ocr_enabled and len(text.strip()) < settings.ocr_min_text_chars:
                try:
                    ocr_text, confidence = ocr_pdf_page(pdf, index, settings.ocr_dpi)
                except OcrUnavailable as exc:
                    raise ParseError(str(exc)) from exc
                if ocr_text.strip():
                    text = ocr_text
                    ocr_used = True
                    ocr_pages += 1
            segments.append(ParsedSegment(text=text, page=index + 1,
                                          ocr=ocr_used, ocr_confidence=confidence))
    return ParsedDocument("pdf", segments, page_count, ocr_pages)


# ---------------------------------------------------------------- 旧版二进制格式（.doc/.xls/.ppt）
def _soffice() -> str | None:
    configured = (settings.soffice_path or "").strip()
    if configured and Path(configured).exists():
        return configured
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    for candidate in _SOFFICE_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return None


def _parse_legacy(path: Path, target_ext: str, parser):
    """用 LibreOffice 无头模式把旧格式转成新版后再解析。"""
    exe = _soffice()
    if not exe:
        raise ParseError(
            f"{path.suffix} 是旧版二进制格式，需要本机安装 LibreOffice 才能转换；"
            f"也可以先用 Office 另存为 {target_ext} 再上传"
        )
    with tempfile.TemporaryDirectory(prefix="docqa-convert-") as tmp:
        # 独立的用户配置目录，避免与用户正在运行的 LibreOffice 实例冲突
        args = [
            exe,
            f"-env:UserInstallation={(Path(tmp) / 'profile').as_uri()}",
            "--headless", "--norestore", "--nolockcheck",
            "--convert-to", target_ext.lstrip("."),
            "--outdir", tmp,
            str(path),
        ]
        try:
            proc = subprocess.run(args, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired as exc:
            raise ParseError("LibreOffice 转换超时（超过 180 秒）") from exc
        converted = sorted(Path(tmp).glob(f"*{target_ext}"))
        if proc.returncode != 0 or not converted:
            detail = (proc.stderr or proc.stdout or b"").decode("utf-8", "replace").strip()[:200]
            raise ParseError(f"LibreOffice 转换失败：{detail or '未生成输出文件'}")
        return parser(converted[0])


# ---------------------------------------------------------------- DOCX
_HEADING_STYLE = re.compile(r"^(heading|标题)\s*\d+$|^title$|^标题$", re.IGNORECASE)


def _ocr_embedded_image(blob: bytes) -> tuple[str, float | None]:
    """对 Office 文档内嵌图片做 OCR；未启用 OCR 或图片格式不支持时返回空串，不影响正文解析。"""
    if not settings.ocr_enabled:
        return "", None
    try:
        from app.ai.ocr import OcrUnavailable, ocr_image_bytes

        return ocr_image_bytes(blob)
    except OcrUnavailable:
        return "", None
    except Exception:  # noqa: BLE001  损坏的图片 / 矢量图（EMF/WMF）等，跳过该图
        return "", None


def _image_relationship_ids(element) -> list[str]:
    """找出段落/表格里引用内嵌图片的 rId（DrawingML 的 a:blip 与 VML 的 v:imagedata）。"""
    ids: list[str] = []
    for node in element.iter():
        tag = node.tag if isinstance(node.tag, str) else ""
        if not (tag.endswith("}blip") or tag.endswith("}imagedata")):
            continue
        for attr, value in node.attrib.items():
            if attr.endswith("}embed") or attr.endswith("}id"):
                if value and value not in ids:
                    ids.append(value)
                break
    return ids


def _parse_docx(path: Path) -> ParsedDocument:
    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = DocxDocument(str(path))
    segments: list[ParsedSegment] = []
    heading: str | None = None
    buf: list[str] = []
    seen_images: set[str] = set()
    ocr_images = 0

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            segments.append(ParsedSegment(text=text, heading=heading))
        buf.clear()

    def add_embedded_images(container) -> None:
        """按出现顺序识别容器里的内嵌图片，识别结果作为独立 OCR 段落追加。"""
        nonlocal ocr_images
        for rid in _image_relationship_ids(container):
            try:
                part = doc.part.related_parts.get(rid)
                blob = getattr(part, "blob", None)
            except Exception:  # noqa: BLE001  外链图片等不在压缩包内的关系
                continue
            if not blob:
                continue
            digest = hashlib.sha1(blob).hexdigest()
            if digest in seen_images:  # 同一张图重复插入只识别一次
                continue
            seen_images.add(digest)
            text, confidence = _ocr_embedded_image(blob)
            if text.strip():
                flush()
                segments.append(
                    ParsedSegment(text=text.strip(), heading=heading, ocr=True, ocr_confidence=confidence)
                )
                ocr_images += 1

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                style_name = (para.style.name if para.style is not None else "") or ""
                if _HEADING_STYLE.match(style_name.strip()):
                    flush()
                    heading = text
                    buf.append(text)
                else:
                    buf.append(text)
            add_embedded_images(child)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    if value and (not cells or cells[-1] != value):  # 合并单元格会重复出现
                        cells.append(value)
                if cells:
                    buf.append(" | ".join(cells))
            add_embedded_images(child)
    flush()
    return ParsedDocument("docx", segments, ocr_pages=ocr_images)


# ---------------------------------------------------------------- XLSX
def _parse_xlsx(path: Path) -> ParsedDocument:
    from openpyxl import load_workbook

    workbook = load_workbook(str(path), read_only=True, data_only=True)
    segments: list[ParsedSegment] = []
    try:
        for sheet in workbook.worksheets:
            rows: list[str] = []
            for row in sheet.iter_rows(values_only=True):
                cells = [str(value).strip() for value in row if value is not None and str(value).strip()]
                if cells:
                    rows.append(" | ".join(cells))
            if rows:
                segments.append(ParsedSegment(text="\n".join(rows), heading=sheet.title))
    finally:
        workbook.close()
    return ParsedDocument("xlsx", segments)


# ---------------------------------------------------------------- PPTX
def _iter_pptx_shapes(shapes):
    """递归展开组合形状，拿到所有叶子形状。"""
    for shape in shapes:
        if hasattr(shape, "shapes"):  # 组合形状
            yield from _iter_pptx_shapes(shape.shapes)
        else:
            yield shape


def _parse_pptx(path: Path) -> ParsedDocument:
    from pptx import Presentation

    prs = Presentation(str(path))
    segments: list[ParsedSegment] = []
    seen_images: set[str] = set()
    ocr_images = 0
    for index, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        ocr_parts: list[str] = []
        confidences: list[float] = []
        for shape in _iter_pptx_shapes(slide.shapes):
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if cells:
                        parts.append(" | ".join(cells))
            if hasattr(shape, "image"):
                try:
                    blob = shape.image.blob
                except Exception:  # noqa: BLE001  外链图片或损坏的图片
                    blob = None
                if not blob:
                    continue
                digest = hashlib.sha1(blob).hexdigest()
                if digest in seen_images:
                    continue
                seen_images.add(digest)
                text, confidence = _ocr_embedded_image(blob)
                if text.strip():
                    ocr_parts.append(text.strip())
                    if confidence is not None:
                        confidences.append(confidence)
                    ocr_images += 1
        text_body = "\n".join(parts)
        if text_body:
            segments.append(ParsedSegment(text=text_body, page=index))
        if ocr_parts:
            avg = round(sum(confidences) / len(confidences), 4) if confidences else None
            segments.append(ParsedSegment(text="\n".join(ocr_parts), page=index,
                                          ocr=True, ocr_confidence=avg))
    return ParsedDocument("pptx", segments, len(prs.slides), ocr_pages=ocr_images)


# ---------------------------------------------------------------- TXT / MD / HTML / CSV / JSON
def _decode(raw: bytes) -> str:
    if b"\x00" in raw[:4096]:
        raise ParseError("文件看起来是二进制内容，不是文本文件")
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ParseError("无法识别文本编码（已尝试 UTF-8 与 GB18030）")


_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


def _parse_text(path: Path, markdown: bool) -> ParsedDocument:
    text = _decode(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    if not markdown:
        return ParsedDocument("txt", [ParsedSegment(text=text)])

    segments: list[ParsedSegment] = []
    heading: str | None = None
    buf: list[str] = []
    in_fence = False

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            segments.append(ParsedSegment(text=body, heading=heading))
        buf.clear()

    for line in text.split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            buf.append(line)
            continue
        match = None if in_fence else _MD_HEADING.match(line)
        if match:
            flush()
            heading = match.group(2).strip()
            buf.append(heading)
        else:
            buf.append(line)
    flush()
    return ParsedDocument("md", segments)


_HTML_DROP = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_HTML_BLOCK = re.compile(r"</?(?:p|div|br|li|tr|h[1-6]|section|article|table|ul|ol)[^>]*>", re.IGNORECASE)
_HTML_TAG = re.compile(r"<[^>]+>")


def _parse_html(path: Path) -> ParsedDocument:
    raw = _decode(path.read_bytes())
    raw = _HTML_DROP.sub(" ", raw)
    raw = _HTML_BLOCK.sub("\n", raw)
    text = html.unescape(_HTML_TAG.sub("", raw))
    text = "\n".join(line.strip() for line in text.split("\n"))
    return ParsedDocument("html", [ParsedSegment(text=re.sub(r"\n{3,}", "\n\n", text).strip())])


def _parse_csv(path: Path) -> ParsedDocument:
    text = _decode(path.read_bytes())
    rows: list[str] = []
    for row in csv.reader(io.StringIO(text)):
        cells = [cell.strip() for cell in row if cell and cell.strip()]
        if cells:
            rows.append(" | ".join(cells))
    body = "\n".join(rows)
    return ParsedDocument("csv", [ParsedSegment(text=body)] if body.strip() else [])


def _parse_json(path: Path) -> ParsedDocument:
    text = _decode(path.read_bytes())
    try:
        text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        pass  # 非法 JSON 按纯文本处理，交给后续清洗
    return ParsedDocument("json", [ParsedSegment(text=text)])


# ---------------------------------------------------------------- 图片（OCR）
def _parse_image(path: Path) -> ParsedDocument:
    if not settings.ocr_enabled:
        raise ParseError("图片需要 OCR 才能提取文字，但当前已关闭 OCR（OCR_ENABLED=false）")
    from app.ai.ocr import OcrUnavailable, ocr_image_bytes

    try:
        text, confidence = ocr_image_bytes(path.read_bytes())
    except OcrUnavailable as exc:
        raise ParseError(str(exc)) from exc
    if not text.strip():
        return ParsedDocument("image", [], 1, 1)
    return ParsedDocument(
        "image",
        [ParsedSegment(text=text, page=1, ocr=True, ocr_confidence=confidence)],
        1, 1,
    )
