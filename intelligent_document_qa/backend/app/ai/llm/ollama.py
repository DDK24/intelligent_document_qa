import json
from typing import Iterator

import httpx

from app.ai.llm.base import LLMError, LLMProvider


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 300.0, client=None):
        super().__init__(model)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._http = client or httpx

    def _payload(self, messages, temperature, max_tokens, stream: bool) -> dict:
        options: dict = {}
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens:
            options["num_predict"] = max_tokens
        return {"model": self.model, "messages": messages, "stream": stream, "options": options}

    def _http_error(self, status: int, text: str) -> LLMError:
        try:
            detail = json.loads(text).get("error", text)
        except ValueError:
            detail = text
        detail = str(detail)[:300]
        if status == 404 and "model" in detail.lower():
            return LLMError(f"Ollama 中没有模型 {self.model}，请先执行：ollama pull {self.model}")
        return LLMError(f"Ollama 返回 HTTP {status}：{detail}")

    def _wrap(self, exc: Exception) -> LLMError:
        if isinstance(exc, httpx.ConnectError):
            return LLMError(f"无法连接 Ollama（{self.base_url}）。请确认 Ollama 已启动并已执行：ollama pull {self.model}")
        if isinstance(exc, httpx.TimeoutException):
            return LLMError("Ollama 响应超时（模型较大或首次加载时可能较慢，请稍后重试）")
        return LLMError(f"调用 Ollama 失败：{type(exc).__name__}")

    def chat(self, messages, temperature=None, max_tokens=None) -> str:
        try:
            resp = self._http.post(f"{self.base_url}/api/chat",
                                   json=self._payload(messages, temperature, max_tokens, False),
                                   timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        if resp.status_code != 200:
            raise self._http_error(resp.status_code, resp.text)
        try:
            return resp.json()["message"]["content"] or ""
        except (KeyError, ValueError, TypeError) as exc:
            raise LLMError("Ollama 返回了无法识别的响应格式") from exc

    def stream_chat(self, messages, temperature=None, max_tokens=None) -> Iterator[str]:
        try:
            with self._http.stream("POST", f"{self.base_url}/api/chat",
                                   json=self._payload(messages, temperature, max_tokens, True),
                                   timeout=self.timeout) as resp:
                if resp.status_code != 200:
                    resp.read()
                    raise self._http_error(resp.status_code, resp.text)
                for line in resp.iter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except ValueError:
                        continue
                    if data.get("error"):
                        raise LLMError(f"Ollama 错误：{str(data['error'])[:300]}")
                    piece = (data.get("message") or {}).get("content")
                    if piece:
                        yield piece
                    if data.get("done"):
                        return
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
