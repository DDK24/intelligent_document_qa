import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { postStream } from "../api/sse";
import type { ChatMessage, ChatSource, Conversation, ConversationDetail, KnowledgeBaseWithCounts } from "../api/types";

interface LiveMessage extends Omit<ChatMessage, "id" | "created_at"> {
  key: string;
  id?: string;
}

function toLive(m: ChatMessage): LiveMessage {
  return { ...m, key: m.id };
}

function SourceList({ sources }: { sources: ChatSource[] }) {
  const [open, setOpen] = useState(false);
  if (sources.length === 0) return null;
  return (
    <div className="sources">
      <button className="link-btn" onClick={() => setOpen(!open)}>
        {open ? "收起引用来源" : `查看引用来源（${sources.length}）`}
      </button>
      {open &&
        sources.map((s) => (
          <div className="source" key={s.rank}>
            <div className="source-head">
              [{s.rank}] 《{s.filename}》{s.page_number ? ` 第 ${s.page_number} 页` : ""}
              <span className="score">相关度 {s.relevance_score.toFixed(3)}</span>
            </div>
            <div className="source-body">{s.snippet}</div>
          </div>
        ))}
    </div>
  );
}

export default function ChatPage() {
  const [kbs, setKbs] = useState<KnowledgeBaseWithCounts[]>([]);
  const [kbId, setKbId] = useState("");
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<LiveMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState("");
  const [rated, setRated] = useState<Record<string, number>>({});
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api<KnowledgeBaseWithCounts[]>("/api/knowledge-bases").then((list) => {
      setKbs(list);
      if (list.length > 0) setKbId(list[0].id);
    }).catch((e: Error) => setError(e.message));
  }, []);

  const loadConvs = useCallback(() => {
    if (!kbId) return;
    api<Conversation[]>(`/api/conversations?kb_id=${kbId}`).then(setConvs).catch(() => undefined);
  }, [kbId]);

  useEffect(() => {
    loadConvs();
    setConvId(null);
    setMessages([]);
  }, [loadConvs]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function openConv(id: string) {
    try {
      const detail = await api<ConversationDetail>(`/api/conversations/${id}`);
      setConvId(id);
      setMessages(detail.messages.map(toLive));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    }
  }

  async function rate(messageId: string, rating: 1 | -1) {
    try {
      await api(`/api/messages/${messageId}/feedback`, { body: { rating } });
      setRated((r) => ({ ...r, [messageId]: rating }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败");
    }
  }

  async function removeConv(id: string) {
    if (!window.confirm("确定删除这个会话？")) return;
    await api(`/api/conversations/${id}`, { method: "DELETE" }).catch(() => undefined);
    if (id === convId) { setConvId(null); setMessages([]); }
    loadConvs();
  }

  async function send() {
    const question = input.trim();
    if (!question || !kbId || busy) return;
    setInput("");
    setError("");
    setBusy(true);
    const answerKey = `a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { key: `u-${Date.now()}`, role: "user", content: question, status: "ok", model_name: null, meta: null, sources: [] },
      { key: answerKey, role: "assistant", content: "", status: "ok", model_name: null, meta: null, sources: [] },
    ]);
    const patch = (fn: (m: LiveMessage) => LiveMessage) =>
      setMessages((prev) => prev.map((m) => (m.key === answerKey ? fn(m) : m)));

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await postStream(
        "/api/chat/stream",
        { knowledge_base_id: kbId, question, conversation_id: convId, mode: mode || null },
        (event, data) => {
          if (event === "meta") setConvId(String(data.conversation_id));
          else if (event === "sources") patch((m) => ({ ...m, sources: data.sources as ChatSource[] }));
          else if (event === "token") patch((m) => ({ ...m, content: m.content + String(data.text) }));
          else if (event === "done") patch((m) => ({ ...m, id: String(data.message_id), model_name: (data.model as string | null) ?? null, meta: data.timings as Record<string, number> }));
          else if (event === "error") {
            setError(String(data.message));
            patch((m) => ({ ...m, status: "error" }));
          }
        },
        controller.signal,
      );
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) {
        setError(e instanceof Error ? e.message : "请求失败");
        patch((m) => ({ ...m, status: "error" }));
      } else {
        patch((m) => ({ ...m, status: "stopped" }));
      }
    } finally {
      setBusy(false);
      abortRef.current = null;
      loadConvs();
    }
  }

  return (
    <div className="chat-layout">
      <aside className="chat-side panel">
        <select value={kbId} onChange={(e) => setKbId(e.target.value)}>
          {kbs.length === 0 && <option value="">请先创建知识库</option>}
          {kbs.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
        </select>
        <select value={mode} onChange={(e) => setMode(e.target.value)} title="检索方式">
          <option value="">检索：默认（混合）</option>
          <option value="hybrid">混合检索</option>
          <option value="vector">仅向量检索</option>
          <option value="keyword">仅关键词检索</option>
        </select>
        <button className="btn block" onClick={() => { setConvId(null); setMessages([]); setError(""); }}>＋ 新对话</button>
        <div className="conv-list">
          {convs.map((c) => (
            <div key={c.id} className={`conv${c.id === convId ? " active" : ""}`}>
              <span onClick={() => openConv(c.id)}>{c.title}</span>
              <button className="link-btn" onClick={() => removeConv(c.id)}>删</button>
            </div>
          ))}
        </div>
      </aside>
      <section className="chat-main panel">
        <div className="messages">
          {messages.length === 0 && <p className="muted">选择知识库后直接提问，回答将附带引用来源。</p>}
          {messages.map((m) => (
            <div key={m.key} className={`msg ${m.role}`}>
              <div className="bubble">
                {m.content || (busy && m.role === "assistant" ? "思考中…" : "")}
                {m.status === "stopped" && <em className="muted">（已停止）</em>}
                {m.status === "error" && m.content === "" && <em className="err-text">生成失败</em>}
              </div>
              {m.role === "assistant" && <SourceList sources={m.sources} />}
              {m.role === "assistant" && m.model_name && (
                <small className="muted">
                  {m.model_name}
                  {m.meta?.total_ms !== undefined && ` · ${(m.meta.total_ms / 1000).toFixed(1)}s`}
                  {m.id && (
                    <span className="feedback">
                      <button className={rated[m.id] === 1 ? "on" : ""} onClick={() => rate(m.id as string, 1)} title="有帮助">👍</button>
                      <button className={rated[m.id] === -1 ? "on" : ""} onClick={() => rate(m.id as string, -1)} title="没帮助">👎</button>
                    </span>
                  )}
                </small>
              )}
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
        {error && <div className="form-error">{error}</div>}
        <div className="composer">
          <textarea
            value={input}
            rows={2}
            placeholder="输入问题，Enter 发送，Shift+Enter 换行"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); }
            }}
          />
          {busy ? (
            <button className="btn danger" onClick={() => abortRef.current?.abort()}>停止</button>
          ) : (
            <button className="btn primary" disabled={!kbId || !input.trim()} onClick={() => void send()}>发送</button>
          )}
        </div>
      </section>
    </div>
  );
}
