"""文本清洗：保守处理，不破坏标题、编号与表格结构。"""
import re
from collections import Counter

from app.ai.parsers import ParsedDocument, ParsedSegment

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_PAGE_NUMBER = re.compile(
    r"^\s*(?:[-—–]\s*)?(?:第\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?\s*(?:页)?(?:\s*[-—–])?\s*$"
)
_LIST_START = re.compile(r"^\s*(?:\d+[.、)）]|[（(]\d+[)）]|[•·●■○◆\-\*]|第.{1,4}[章节条款])")
_TERMINAL = "。！？；：.!?;:”」』）)》】…"


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").translate(_ZERO_WIDTH)
    text = _CONTROL.sub("", text)
    lines = [re.sub(r"[ \t\u3000\xa0]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _is_cjk(ch: str) -> bool:
    return ord(ch) > 0x2E80


def reflow_paragraphs(text: str) -> str:
    """把 PDF 因版面产生的硬换行合并回段落。

    规则：上一行较长（≥20 字符）且不以句末标点结束，下一行不是列表项/章节标题，则认为是同一段。
    中日韩字符之间直接拼接，其余用空格连接。
    """
    out: list[str] = []
    buf = ""
    prev_len = 0
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            if buf:
                out.append(buf)
                buf = ""
            prev_len = 0
            continue
        if buf and prev_len >= 20 and buf[-1] not in _TERMINAL and not _LIST_START.match(line):
            joiner = "" if (_is_cjk(buf[-1]) and _is_cjk(line[0])) else " "
            buf += joiner + line
        else:
            if buf:
                out.append(buf)
            buf = line
        prev_len = len(line)
    if buf:
        out.append(buf)
    return "\n".join(out)


def _normalize_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip())


def _strip_repeated_headers_footers(segments: list[ParsedSegment]) -> None:
    pages = [s for s in segments if s.page is not None]
    if len(pages) < 3:
        return
    counter: Counter[str] = Counter()
    for seg in pages:
        keys = {_normalize_key(l) for l in seg.text.split("\n") if l.strip() and len(l.strip()) <= 60}
        counter.update(keys)
    threshold = max(3, int(len(pages) * 0.6))
    repeated = {k for k, c in counter.items() if c >= threshold}
    if not repeated:
        return
    for seg in pages:
        seg.text = "\n".join(l for l in seg.text.split("\n") if _normalize_key(l) not in repeated)


def clean_document(doc: ParsedDocument) -> ParsedDocument:
    """清洗解析结果，返回新的 ParsedDocument（丢弃清洗后为空的段）。"""
    segments = [
        ParsedSegment(clean_text(s.text), s.page, s.heading, s.ocr, s.ocr_confidence)
        for s in doc.segments
    ]
    if doc.kind == "pdf":
        _strip_repeated_headers_footers(segments)
        for seg in segments:
            seg.text = "\n".join(l for l in seg.text.split("\n") if not _PAGE_NUMBER.match(l))
            seg.text = reflow_paragraphs(clean_text(seg.text))
    segments = [s for s in segments if s.text.strip()]
    return ParsedDocument(doc.kind, segments, doc.page_count, doc.ocr_pages)
