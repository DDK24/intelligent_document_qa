import { ApiError, authHeaders, formatDetail, tokenStore } from "./client";

export type SseHandler = (event: string, data: Record<string, unknown>) => void;

/** POST + SSE（EventSource 不支持 POST 与自定义请求头，所以手动解析） */
export async function postStream(path: string, body: unknown, onEvent: SseHandler, signal?: AbortSignal): Promise<void> {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.ok || !response.body) {
    let message = `请求失败（${response.status}）`;
    try {
      const data = await response.json();
      if (data && "detail" in data) message = formatDetail(data.detail);
    } catch {
      /* 保留默认文案 */
    }
    if (response.status === 401 && tokenStore.get()) {
      tokenStore.clear();
      window.dispatchEvent(new Event("auth:logout"));
    }
    throw new ApiError(response.status, message);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let index = buffer.indexOf("\n\n");
    while (index >= 0) {
      const block = buffer.slice(0, index);
      buffer = buffer.slice(index + 2);
      let name = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) name = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) onEvent(name, JSON.parse(data) as Record<string, unknown>);
      index = buffer.indexOf("\n\n");
    }
  }
}
