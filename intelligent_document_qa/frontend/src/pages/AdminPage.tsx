import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { AdminStats, Latency, LogItem, Page, User } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { formatBytes, formatTime } from "../utils";

type Tab = "stats" | "users" | "logs" | "system";

const fmtMs = (v: number | null) => (v === null ? "—" : `${Math.round(v)} ms`);

function LatencyRow({ label, l }: { label: string; l: Latency }) {
  return (
    <tr><td>{label}</td><td>{l.samples}</td><td>{fmtMs(l.avg_ms)}</td><td>{fmtMs(l.p50_ms)}</td><td>{fmtMs(l.p95_ms)}</td></tr>
  );
}

function StatsTab() {
  const [s, setS] = useState<AdminStats | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<AdminStats>("/api/admin/stats").then(setS).catch((e: Error) => setError(e.message)); }, []);
  if (error) return <div className="form-error">{error}</div>;
  if (!s) return <p className="muted">加载中…</p>;
  const max = Math.max(1, ...s.qa.per_day.map((d) => d.count));
  return (
    <>
      <section className="cards">
        <article className="card"><span>用户</span><strong>{s.users.total}</strong><small>启用 {s.users.active} · 管理员 {s.users.admins}</small></article>
        <article className="card"><span>知识库 / 文档</span><strong>{s.knowledge_bases} / {s.documents.total}</strong><small>{s.chunks} 个分块</small></article>
        <article className="card"><span>解析成功率</span>
          <strong>{s.documents.parse_success_rate === null ? "—" : `${(s.documents.parse_success_rate * 100).toFixed(1)}%`}</strong>
          <small>{Object.entries(s.documents.by_status).map(([k, v]) => `${k}:${v}`).join(" ") || "暂无文档"}</small></article>
        <article className="card"><span>问答次数</span><strong>{s.qa.total}</strong><small>失败 {s.qa.errors} · 👍{s.feedback.up} 👎{s.feedback.down}</small></article>
      </section>
      <section className="panel">
        <h3>近 7 天问答次数</h3>
        <div className="bars">
          {s.qa.per_day.map((d) => (
            <div className="bar-col" key={d.date}>
              <div className="bar" style={{ height: `${(d.count / max) * 100}%` }} title={`${d.count} 次`} />
              <small>{d.date.slice(5)}</small><small>{d.count}</small>
            </div>
          ))}
        </div>
      </section>
      <section className="panel" style={{ marginTop: 16 }}>
        <h3>响应耗时（成功的问答）</h3>
        <table><thead><tr><th>阶段</th><th>样本数</th><th>平均</th><th>中位数</th><th>P95</th></tr></thead>
          <tbody>
            <LatencyRow label="检索" l={s.qa.latency_retrieval} />
            <LatencyRow label="首 token" l={s.qa.latency_first_token} />
            <LatencyRow label="模型生成" l={s.qa.latency_llm} />
            <LatencyRow label="整体" l={s.qa.latency_total} />
          </tbody></table>
      </section>
      <section className="panel" style={{ marginTop: 16 }}>
        <h3>最近的失败记录</h3>
        {s.recent_errors.length === 0 ? <p className="muted">暂无</p> : s.recent_errors.map((e, i) => (
          <div className="status-row" key={i}><span>{formatTime(e.time)} · {e.action}</span><b className="warn">{String(e.detail?.error ?? "")}</b></div>
        ))}
      </section>
    </>
  );
}

function UsersTab() {
  const { user: me } = useAuth();
  const [data, setData] = useState<Page<User>>({ total: 0, items: [] });
  const [q, setQ] = useState("");
  const [message, setMessage] = useState("");
  const load = useCallback(() => {
    api<Page<User>>(`/api/admin/users?page_size=100&q=${encodeURIComponent(q)}`).then(setData).catch((e: Error) => setMessage(e.message));
  }, [q]);
  useEffect(load, [load]);
  async function patch(u: User, body: Record<string, unknown>) {
    try { await api(`/api/admin/users/${u.id}`, { method: "PATCH", body }); setMessage(""); load(); }
    catch (e) { setMessage(e instanceof Error ? e.message : "操作失败"); }
  }
  return (
    <section className="panel table-wrap">
      <div className="toolbar"><input placeholder="搜索用户名/邮箱" value={q} onChange={(e) => setQ(e.target.value)} /><span className="muted">共 {data.total} 人</span></div>
      {message && <div className="form-error">{message}</div>}
      <table>
        <thead><tr><th>用户名</th><th>邮箱</th><th>角色</th><th>状态</th><th>最近登录</th><th>操作</th></tr></thead>
        <tbody>
          {data.items.map((u) => (
            <tr key={u.id}>
              <td>{u.username}</td><td>{u.email ?? "—"}</td><td>{u.role === "admin" ? "管理员" : "用户"}</td>
              <td><span className={`badge ${u.is_active ? "completed" : "failed"}`}>{u.is_active ? "启用" : "已禁用"}</span></td>
              <td>{formatTime(u.last_login_at)}</td>
              <td className="row-actions">
                {u.id !== me?.id && <>
                  <button className="btn small" onClick={() => patch(u, { is_active: !u.is_active })}>{u.is_active ? "禁用" : "启用"}</button>
                  <button className="btn small" onClick={() => patch(u, { role: u.role === "admin" ? "user" : "admin" })}>{u.role === "admin" ? "取消管理员" : "设为管理员"}</button>
                  <button className="btn small" onClick={() => { const p = window.prompt(`为 ${u.username} 设置新密码（8 位以上，含字母和数字）`); if (p) void patch(u, { new_password: p }); }}>重置密码</button>
                </>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function LogsTab() {
  const [data, setData] = useState<{ total: number; items: LogItem[] }>({ total: 0, items: [] });
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("");
  const [onlyFail, setOnlyFail] = useState(false);
  useEffect(() => {
    const params = new URLSearchParams({ page: String(page), page_size: "30" });
    if (action) params.set("action", action);
    if (onlyFail) params.set("success", "false");
    api<{ total: number; items: LogItem[] }>(`/api/admin/logs?${params}`).then(setData).catch(() => undefined);
  }, [page, action, onlyFail]);
  const pages = Math.max(1, Math.ceil(data.total / 30));
  return (
    <section className="panel table-wrap">
      <div className="toolbar">
        <input placeholder="操作类型，如 login" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} />
        <label style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" checked={onlyFail} onChange={(e) => { setOnlyFail(e.target.checked); setPage(1); }} />只看失败</label>
        <span className="muted">共 {data.total} 条</span>
      </div>
      <table>
        <thead><tr><th>时间</th><th>用户</th><th>操作</th><th>结果</th><th>详情</th><th>IP</th></tr></thead>
        <tbody>
          {data.items.map((l) => (
            <tr key={l.id}>
              <td>{formatTime(l.time)}</td><td>{l.username ?? "—"}</td><td>{l.action}</td>
              <td><span className={`badge ${l.success ? "completed" : "failed"}`}>{l.success ? "成功" : "失败"}</span></td>
              <td className="muted">{l.detail ? JSON.stringify(l.detail) : ""}</td><td>{l.ip ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="toolbar" style={{ marginTop: 12 }}>
        <button className="btn small" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button>
        <span>{page} / {pages}</span>
        <button className="btn small" disabled={page >= pages} onClick={() => setPage(page + 1)}>下一页</button>
      </div>
    </section>
  );
}

interface SystemInfo {
  pgvector_version: string | null; upload_dir: string; upload_bytes: number; disk_free_bytes: number; app_env: string;
  embedding: { provider: string; model: string; dim: number };
  llm: { source: string; provider: string; model: string | null };
  retrieval: { mode: string; top_k: number; threshold: number; reranker: string; chunk_size: number; chunk_overlap: number };
}

function SystemTab() {
  const [s, setS] = useState<SystemInfo | null>(null);
  useEffect(() => { api<SystemInfo>("/api/admin/system").then(setS).catch(() => undefined); }, []);
  if (!s) return <p className="muted">加载中…</p>;
  const rows: [string, string][] = [
    ["运行环境", s.app_env], ["数据库", "已连接"], ["pgvector 版本", s.pgvector_version ?? "未启用"],
    ["Embedding", `${s.embedding.provider} · ${s.embedding.model} · ${s.embedding.dim} 维`],
    ["对话模型", `${s.llm.provider} · ${s.llm.model ?? "未设置"}（${s.llm.source === "database" ? "数据库配置" : ".env"}）`],
    ["检索", `${s.retrieval.mode} · Top-${s.retrieval.top_k} · 阈值 ${s.retrieval.threshold} · 重排序 ${s.retrieval.reranker}`],
    ["切片", `${s.retrieval.chunk_size} 字 / 重叠 ${s.retrieval.chunk_overlap}`],
    ["上传目录", `${s.upload_dir}（已用 ${formatBytes(s.upload_bytes)}，磁盘剩余 ${formatBytes(s.disk_free_bytes)}）`],
  ];
  return <section className="panel">{rows.map(([k, v]) => <div className="status-row" key={k}><span>{k}</span><b>{v}</b></div>)}</section>;
}

export default function AdminPage({ embedded = false }: { embedded?: boolean }) {
  const [tab, setTab] = useState<Tab>("stats");
  const tabs: [Tab, string][] = [["stats", "运行统计"], ["users", "用户管理"], ["logs", "操作日志"], ["system", "系统状态"]];
  return (
    <>
      {!embedded && (
        <header className="topbar"><div><div className="eyebrow">ADMINISTRATION</div><h1>系统管理</h1><p>所有数据均来自真实的数据库记录。</p></div></header>
      )}
      <div className="tabs">{tabs.map(([k, label]) => <button key={k} className={`tab${tab === k ? " active" : ""}`} onClick={() => setTab(k)}>{label}</button>)}</div>
      {tab === "stats" && <StatsTab />}{tab === "users" && <UsersTab />}{tab === "logs" && <LogsTab />}{tab === "system" && <SystemTab />}
    </>
  );
}
