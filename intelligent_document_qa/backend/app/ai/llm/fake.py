import re
from typing import Iterator

from app.ai.llm.base import LLMProvider


class FakeProvider(LLMProvider):
    """演示/测试用：不调用任何模型，直接摘录第一条参考资料。"""

    name = "fake"

    def __init__(self, model: str = "extractive-demo"):
        super().__init__(model or "extractive-demo")

    def _answer(self, messages: list[dict]) -> str:
        last = messages[-1]["content"] if messages else ""
        match = re.search(r"\[1\][^\n]*\n(.+?)(?:\n\[2\]|\n\n问题：|$)", last, re.S)
        if not match:
            return "（演示模式）根据当前知识库内容无法确认。"
        return f"（演示模式，未调用大模型）相关资料：{match.group(1).strip()[:150]} [1]"

    def chat(self, messages, temperature=None, max_tokens=None) -> str:
        return self._answer(messages)

    def stream_chat(self, messages, temperature=None, max_tokens=None) -> Iterator[str]:
        text = self._answer(messages)
        for i in range(0, len(text), 8):
            yield text[i:i + 8]
