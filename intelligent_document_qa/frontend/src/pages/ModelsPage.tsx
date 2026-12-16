import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { ActiveModel, ModelConfig } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import Modal from "../components/Modal";

interface TestResult { ok: boolean; error?: string; latency_ms?: number; model?: string; reply?: string; dim?: number }
interface EmbeddingInfo { provider: string; model: string; dim: number; note: string }

const EMPTY = { name: "", provider: "ollama", base_url: "", model_name: "", api_key: "", temperature: 0.2, max_tokens: "" };

export default function ModelsPage({ embedded = false }: { embedded?: boolean }) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [active, setActive] = useState<ActiveModel | null>(null);
  const [embedding, setEmbedding] = useState<EmbeddingInfo | null>(null);
  const [configs, setConfigs] = useState<ModelConfig[]>([]);
  const [results, setResults] = useState<Record<string, TestResult>>({});
  const [message, setMessage] = useState("");
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [formError, setFormError] = useState("");

  const load = useCallback(() => {
    api<ActiveModel>("/api/models/active").then(setActive).catch((e: Error) => setMessage(e.message));
    api<EmbeddingInfo>("/api/models/embedding").then(setEmbedding).catch(() => undefined);
    if (isAdmin) api<ModelConfig[]>("/api/models").then(setConfigs).catch((e: Error) => setMessage(e.message));
  }, [isAdmin]);
  useEffect(load, [load]);

  function openForm(cfg: ModelConfig | "new") {
    setFormError("");
    if (cfg === "new") { setForm(EMPTY); setEditing("new"); return; }
    setForm({ name: cfg.name, provider: cfg.provider, base_url: cfg.base_url ?? "", model_name: cfg.model_name,
      api_key: "", temperature: cfg.temperature, max_tokens: cfg.max_tokens ? String(cfg.max_tokens) : "" });
    setEditing(cfg.id);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    const body: Record<string, unknown> = {
      name: form.name, provider: form.provider, base_url: form.base_url || null, model_name: form.model_name,
      temperature: Number(form.temperature), max_tokens: form.max_tokens ? Number(form.max_tokens) : null,
    };
    if (form.api_key) body.api_key = form.api_key; // 留空 = 保持原密钥
    try {
      if (editing === "new") await api("/api/models", { body });
      else await api(`/api/models/${editing}`, { method: "PUT", body });
      setEditing(null);
      load();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "保存失败");
    }
  }

  async function run<T>(fn: () => Promise<T>) {
    try { await fn(); load(); } catch (e) { setMessage(e instanceof Error ? e.message : "操作失败"); }
  }

  async function test(id: string, path: string) {
    try {
      const res = await api<TestResult>(path, { method: "POST" });
      setResults((r) => ({ ...r, [id]: res }));
    } catch (e) {
      setResults((r) => ({ ...r, [id]: { ok: false, error: e instanceof Error ? e.message : "测试失败" } }));
    }
  }

  const show = (id: string) => {
    const r = results[id];
    if (!r) return null;
    return r.ok
      ? <div className="ok small-text">连通 · {r.latency_ms} ms{r.model ? ` · ${r.model}` : ""}{r.dim ? ` · ${r.dim} 维` : ""}</div>
      : <div className="err-text">{r.error}</div>;
  };

  return (
    <>
      {!embedded && (
        <header className="topbar">
          <div><div className="eyebrow">MODEL SETTINGS</div><h1>模型设置</h1><p>在线 API 与本地 Ollama 可随时切换，无需改动业务代码。</p></div>
          {isAdmin && <button className="btn primary" onClick={() => openForm("new")}>新增模型配置</button>}
        </header>
      )}
      {message && <div className="form-error">{message}</div>}

      <section className="panel">
        <h3>当前生效的对话模型</h3>
        {active && (
          <div className="status-row"><span>{active.name}（{active.source === "database" ? "数据库配置" : "来自 .env"}）</span>
            <b className="ok">{active.provider} · {active.model ?? "未设置"}</b></div>
        )}
        {embedding && (
          <>
            <div className="status-row"><span>Embedding 模型</span><b>{embedding.provider} · {embedding.model} · {embedding.dim} 维</b></div>
            <p className="hint">{embedding.note}</p>
            {isAdmin && <><button className="btn small" onClick={() => test("embedding", "/api/models/embedding/test")}>测试 Embedding</button>{show("embedding")}</>}
          </>
        )}
        {!isAdmin && <p className="hint">只有管理员可以修改模型配置。</p>}
      </section>

      {isAdmin && (
        <section className="panel" style={{ marginTop: 16 }}>
          <h3>模型配置</h3>
          <div className="row-actions" style={{ marginBottom: 12 }}>
            {embedded && <button className="btn primary small" onClick={() => openForm("new")}>新增模型配置</button>}
            <button className="btn small" onClick={() => test("env", "/api/models/test-env")}>测试 .env 默认配置</button>
            <button className="btn small" onClick={() => run(() => api("/api/models/deactivate", { method: "POST" }))}>回退到 .env 默认</button>
          </div>
          {show("env")}
          {configs.length === 0 && <p className="muted">尚未创建配置，当前使用 .env 默认配置。</p>}
          {configs.map((c) => (
            <div className="status-row" key={c.id} style={{ alignItems: "flex-start" }}>
              <div>
                <b>{c.name}</b> {c.is_active && <span className="badge completed">使用中</span>}
                <div className="hint">{c.provider} · {c.model_name}{c.base_url ? ` · ${c.base_url}` : ""}{c.has_api_key ? ` · Key ${c.api_key_masked}` : ""}</div>
                {show(c.id)}
              </div>
              <div className="row-actions">
                <button className="btn small" onClick={() => test(c.id, `/api/models/${c.id}/test`)}>测试</button>
                {!c.is_active && <button className="btn small" onClick={() => run(() => api(`/api/models/${c.id}/activate`, { method: "POST" }))}>启用</button>}
                <button className="btn small" onClick={() => openForm(c)}>编辑</button>
                <button className="btn small danger" onClick={() => window.confirm("确定删除该配置？") && run(() => api(`/api/models/${c.id}`, { method: "DELETE" }))}>删除</button>
              </div>
            </div>
          ))}
        </section>
      )}

      {editing && (
        <Modal title={editing === "new" ? "新增模型配置" : "编辑模型配置"} onClose={() => setEditing(null)}>
          <form className="stack" onSubmit={save}>
            <label>名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
            <label>类型
              <select value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
                <option value="ollama">本地 Ollama</option>
                <option value="openai">在线 API（OpenAI 兼容）</option>
                <option value="fake">演示模式（不调用模型）</option>
              </select>
            </label>
            <label>服务地址{form.provider === "openai" ? "（如 https://api.openai.com/v1）" : "（Ollama 留空用默认）"}
              <input value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></label>
            <label>模型名称<input value={form.model_name} onChange={(e) => setForm({ ...form, model_name: e.target.value })} required /></label>
            {form.provider === "openai" && (
              <label>API Key（编辑时留空表示不修改）<input type="password" value={form.api_key} autoComplete="off"
                onChange={(e) => setForm({ ...form, api_key: e.target.value })} /></label>
            )}
            <label>Temperature<input type="number" step="0.1" min="0" max="2" value={form.temperature}
              onChange={(e) => setForm({ ...form, temperature: Number(e.target.value) })} /></label>
            <label>最大输出 Token（可选）<input type="number" min="1" value={form.max_tokens}
              onChange={(e) => setForm({ ...form, max_tokens: e.target.value })} /></label>
            {formError && <div className="form-error">{formError}</div>}
            <button className="btn primary">保存</button>
          </form>
        </Modal>
      )}
    </>
  );
}
