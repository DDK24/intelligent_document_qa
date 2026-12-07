"""关键词检索用的轻量分词：中文按字二元组，英文/数字按词。无需第三方分词库。

为了不依赖 PostgreSQL 对中文的分词/区域设置，入库与查询都把词元编码成纯 ASCII
（非 ASCII 词元 -> 'x' + 各字符十六进制码点），再交给 'simple' 全文检索配置。
"""
import re

_TOKEN = re.compile(r"([\u3400-\u9fff]+)|([a-z0-9]+)")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN.finditer(text.lower()):
        run, word = match.group(1), match.group(2)
        if run:
            # 单个汉字（如“与”“的”）几乎都是虚词，噪声大于信息，丢弃；单字查询交给向量检索
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
        elif len(word) >= 2:
            tokens.append(word)
    return tokens


def encode_token(token: str) -> str:
    return token if token.isascii() else "x" + "".join(f"{ord(c):04x}" for c in token)


def search_text_for(text: str) -> str:
    """写入 document_chunks.search_text 的内容。"""
    return " ".join(encode_token(t) for t in tokenize(text))


def query_terms(query: str, limit: int = 40) -> list[str]:
    """查询词元（去重、保序、限量）。"""
    seen: dict[str, None] = {}
    for token in tokenize(query):
        seen.setdefault(token, None)
        if len(seen) >= limit:
            break
    return list(seen)


def to_tsquery_string(terms: list[str]) -> str:
    """OR 连接的 tsquery 文本；词元已是纯 ASCII 字母数字，无需转义。"""
    return " | ".join(encode_token(t) for t in terms)


def coverage(terms: list[str], text: str) -> float:
    """查询词元在文本中出现的比例。"""
    if not terms:
        return 0.0
    present = set(tokenize(text))
    return sum(1 for t in terms if t in present) / len(terms)
