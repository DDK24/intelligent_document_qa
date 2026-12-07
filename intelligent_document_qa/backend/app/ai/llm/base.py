from abc import ABC, abstractmethod
from typing import Iterator


class LLMError(Exception):
    """调用大模型失败，message 面向用户展示（不得包含密钥）。"""


class LLMProvider(ABC):
    name = "base"

    def __init__(self, model: str):
        self.model = model

    @abstractmethod
    def chat(self, messages: list[dict], temperature: float | None = None,
             max_tokens: int | None = None) -> str: ...

    @abstractmethod
    def stream_chat(self, messages: list[dict], temperature: float | None = None,
                    max_tokens: int | None = None) -> Iterator[str]: ...

    @property
    def display_name(self) -> str:
        return f"{self.name}:{self.model}"
