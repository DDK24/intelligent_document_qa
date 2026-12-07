"""文档解析：PDF / DOCX / TXT / Markdown -> 带位置信息的文本段。"""
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings


class ParseError(Exception):
    """解析失败，message 面向用户展示。"""


@dataclass
class ParsedSegment:
    text: str
    page: int | None = None      # PDF 页码（从 1 开始）
    heading: str | None = None   # DOCX/Markdown 的所属标题


@dataclass
class ParsedDocument:
    kind: str                    # pdf / docx / txt / md
    segments: list[ParsedSegment] = field(default_factory=list)
    page_count: int | None = None

    @property
    def char_count(self) -> int:
        return sum(len(s.text) for s in self.segments)


def parse_file(path: Path, ext: str) -> ParsedDocument:
    ext = ext.lower()
    try:
        if ext == ".pdf":
            doc = _parse_pdf(path)
        elif ext == ".docx":
            doc = _parse_docx(path)
        elif ext == ".txt":
            doc = _parse_text(path, markdown=False)
        elif ext == ".md":
            doc = _parse_text(path, markdown=True)
        else:
            raise ParseError(f"不支持的文件类型：{ext}")
    except ParseError:
        raise
    except Exception as exc:  # noqa: BLE001  第三方库异常统一转成可读错误
        raise ParseError(f"文件解析失败：{type(exc).__name__}: {exc}") from exc
    if doc.char_count > settings.max_parsed_chars:
        raise ParseError(f"解析后的文本过长（{doc.char_count} 字符），超过上限 {settings.max_parsed_chars}")
    if not "".join(s.text for s in doc.segments).strip():
        if ext == ".pdf":
            raise ParseError("未能从 PDF 中提取到文本，可能是扫描件（图片）。当前版本未启用 OCR。")
        raise ParseError("文档内容为空")
    return doc


# ---------------------------------------------------------------- PDF
def _parse_pdf(path: Path) -> ParsedDocument:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        fitz = None

    segments: list[ParsedSegment] = []
    if fitz is not None:
        with fitz.open(str(path)) as pdf:
            if pdf.needs_pass:
                raise ParseError("PDF 已加密，无法解析")
            page_count = pdf.page_count
            for index, page in enumerate(pdf, start=1):
                segments.append(ParsedSegment(text=page.get_text("text"), page=index))
        return ParsedDocument("pdf", segments, page_count)

    # 回退：纯 Python 的 pypdf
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
    for index, page in enumerate(reader.pages, start=1):
        segments.append(ParsedSegment(text=page.extract_text() or "", page=index))
    return ParsedDocument("pdf", segments, len(reader.pages))


# ---------------------------------------------------------------- DOCX
_HEADING_STYLE = re.compile(r"^(heading|标题)\s*\d+$|^title$|^标题$", re.IGNORECASE)


def _parse_docx(path: Path) -> ParsedDocument:
    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = DocxDocument(str(path))
    segments: list[ParsedSegment] = []
    heading: str | None = None
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            segments.append(ParsedSegment(text=text, heading=heading))
        buf.clear()

    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name if para.style is not None else "") or ""
            if _HEADING_STYLE.match(style_name.strip()):
                flush()
                heading = text
                buf.append(text)
            else:
                buf.append(text)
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
    flush()
    return ParsedDocument("docx", segments)


# ---------------------------------------------------------------- TXT / MD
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
