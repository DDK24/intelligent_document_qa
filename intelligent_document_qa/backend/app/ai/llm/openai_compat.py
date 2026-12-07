import json
from typing import Iterator

import httpx

from app.ai.llm.base import LLMError, LLMProvider


class OpenAICompatibleProvider(LLMProvider):
    """兼容 OpenAI Chat Completions 协议的在线服务（OpenAI、DeepSeek、通义、智谱等）。

    base_url 填到版本路径，例如 https://api.openai.com/v1；不同厂商细节可能略有差异，需实测。
    """

    name = "openai"

    def __init__(self, base_url: str, api_key: str | None, model: str,
                 timeout: float = 120.0, client=None):
        super().__init__(model)
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._http = client or httpx

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _payload(self, messages, temperature, max_tokens, stream: bool) -> dict:
        body: dict = {"model": self.model, "messages": messages, "stream": stream}
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens:
            body["max_tokens"] = max_tokens
        return body

    def _http_error(self, status: int, text: str) -> LLMError:
        hint = {401: "（API Key 无效或未填写）", 403: "（无权限）", 404: "（接口地址或模型名不正确）",
                429: "（请求过多或额度不足）"}.get(status, "")
        return LLMError(f"在线模型返回 HTTP {status}{hint}：{text[:300]}")

    def _wrap(self, exc: Exception) -> LLMError:
        if isinstance(exc, httpx.TimeoutException):
            return LLMError("在线模型响应超时")
        return LLMError(f"无法连接在线模型服务（{self.base_url}）：{type(exc).__name__}")

    def chat(self, messages, temperature=None, max_tokens=None) -> str:
        try:
            resp = self._http.post(f"{self.base_url}/chat/completions", headers=self._headers(),
                                   json=self._payload(messages, temperature, max_tokens, False),
                                   timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
        if resp.status_code != 200:
            raise self._http_error(resp.status_code, resp.text)
        try:
            return resp.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LLMError("在线模型返回了无法识别的响应格式") from exc

    def stream_chat(self, messages, temperature=None, max_tokens=None) -> Iterator[str]:
        try:
            with self._http.stream("POST", f"{self.base_url}/chat/completions", headers=self._headers(),
                                   json=self._payload(messages, temperature, max_tokens, True),
                                   timeout=self.timeout) as resp:
                if resp.status_code != 200:
                    resp.read()
                    raise self._http_error(resp.status_code, resp.text)
                for line in resp.iter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        choices = json.loads(data).get("choices") or []
                    except ValueError:
                        continue
                    if not choices:  # 某些服务会在末尾发送仅含 usage 的块
                        continue
                    piece = (choices[0].get("delta") or {}).get("content")
                    if piece:
                        yield piece
        except httpx.HTTPError as exc:
            raise self._wrap(exc) from exc
