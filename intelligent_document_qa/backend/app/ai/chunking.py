"""文本切片：段落优先，长度受限，相邻块按句子边界适度重叠。"""
import re
from dataclasses import dataclass

from app.ai.parsers import ParsedSegment


@dataclass
class Chunk:
    index: int
    content: str
    page_number: int | None = None
    page_end: int | None = None
    heading: str | None = None
    ocr: bool = False                 # 内容是否含 OCR 识别结果
    ocr_confidence: float | None = None  # 含 OCR 时的平均置信度


@dataclass
class _Unit:
    text: str
    page: int | None
    heading: str | None
    ocr: bool = False
    ocr_confidence: float | None = None


_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+")
_SOFT_BREAK = "，,、 \t"


def _hard_split(text: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    while len(text) > max_chars:
        cut = max(text.rfind(ch, 0, max_chars) for ch in _SOFT_BREAK)
        if cut < max_chars // 2:
            cut = max_chars - 1
        pieces.append(text[: cut + 1].strip())
        text = text[cut + 1:]
    if text.strip():
        pieces.append(text.strip())
    return [p for p in pieces if p]


def _split_long_paragraph(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    sentences: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(paragraph):
        sentence = sentence.strip()
        if not sentence:
            continue
        sentences.extend(_hard_split(sentence, max_chars) if len(sentence) > max_chars else [sentence])
    pieces: list[str] = []
    cur = ""
    for sentence in sentences:
        if cur and len(cur) + len(sentence) > max_chars:
            pieces.append(cur)
            cur = sentence
        else:
            cur += sentence if (not cur or cur[-1] in "。！？!?；;" ) else (" " + sentence)
    if cur:
        pieces.append(cur)
    return pieces


def chunk_segments(
    segments: list[ParsedSegment],
    max_chars: int = 500,
    overlap: int = 80,
    min_chars: int = 40,
) -> list[Chunk]:
    if max_chars < 50:
        raise ValueError("max_chars 不能小于 50")
    overlap = max(0, min(overlap, max_chars // 2))

    units: list[_Unit] = []
    for seg in segments:
        for paragraph in re.split(r"\n+", seg.text):
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            for piece in _split_long_paragraph(paragraph, max_chars):
                units.append(_Unit(piece, seg.page, seg.heading, seg.ocr, seg.ocr_confidence))

    chunks: list[Chunk] = []
    cur: list[_Unit] = []
    cur_len = 0
    new_units = 0  # 当前块中非“重叠携带”的单元数

    def emit() -> None:
        body = "\n".join(u.text for u in cur)
        heading = cur[0].heading
        content = f"{heading}\n{body}" if heading and not body.startswith(heading) else body
        pages = [u.page for u in cur if u.page is not None]
        ocr_units = [u for u in cur if u.ocr]
        scores = [u.ocr_confidence for u in ocr_units if u.ocr_confidence is not None]
        chunks.append(
            Chunk(
                index=len(chunks),
                content=content,
                page_number=pages[0] if pages else None,
                page_end=pages[-1] if pages else None,
                heading=heading,
                ocr=bool(ocr_units),
                ocr_confidence=round(sum(scores) / len(scores), 4) if scores else None,
            )
        )

    for unit in units:
        if cur and cur_len + 1 + len(unit.text) > max_chars:
            emit()
            carry: list[_Unit] = []
            carried = 0
            if overlap:
                for prev in reversed(cur):
                    if carried + len(prev.text) + 1 > overlap:
                        break
                    carry.insert(0, prev)
                    carried += len(prev.text) + 1
            while carry and carried + len(unit.text) + 1 > max_chars:
                dropped = carry.pop(0)
                carried -= len(dropped.text) + 1
            cur, cur_len, new_units = carry, carried, 0
        cur.append(unit)
        cur_len += len(unit.text) + 1
        new_units += 1

    if cur and new_units > 0:
        emit()

    # 末尾过短的块并入前一块，避免产生无意义的碎片
    if len(chunks) >= 2 and len(chunks[-1].content) < min_chars:
        last = chunks.pop()
        prev = chunks[-1]
        if len(prev.content) + len(last.content) <= int(max_chars * 1.5):
            prev.content = prev.content + "\n" + last.content
            prev.page_end = last.page_end or prev.page_end
        else:
            chunks.append(last)
    return chunks
