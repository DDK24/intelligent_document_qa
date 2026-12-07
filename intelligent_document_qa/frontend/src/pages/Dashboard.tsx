import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ActiveModel, KnowledgeBaseWithCounts } from "../api/types";
import { useAuth } from "../auth/AuthContext";

interface DbHealth {
  status: string;
  database?: string;
  pgvector?: boolean;
  detail?: string;
}

export default function Dashboard() {
  const { user } = useAuth();
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [db, setDb] = useState<DbHealth | null>(null);
  const [kbs, setKbs] = useState<KnowledgeBaseWithCounts[] | null>(null);
  const [model, setModel] = useState<ActiveModel | null>(null);

  useEffect(() => {
    api<KnowledgeBaseWithCounts[]>("/api/knowledge-bases").then(setKbs).catch(() => setKbs([]));
    api<ActiveModel>("/api/models/active").then(setModel).catch(() => undefined);
    fetch("/health")
      .then((r) => setBackendOk(r.ok))
      .catch(() => setBackendOk(false));
    fetch("/health/db")
      .then((r) => r.json())
      .then(setDb)
      .catch(() => setDb({ status: "error", detail: "无法连接后端" }));
  }, []);

  return (
    <>
      <header className="topbar">
        <div>
          <div className="eyebrow">INTELLIGENT KNOWLEDGE WORKSPACE</div>
          <h1>智能文档管理与知识问答系统</h1>
          <p>把分散的文档转化为可检索、可问答、可追溯的知识。</p>
        </div>
        <span className="tag">开发环境</span>
      </header>

      <section className="welcome">
        <div>
          <div className="eyebrow light">WELCOME</div>
          <h2>你好，{user?.username}</h2>
          <p>{user?.role === "admin" ? "当前身份：管理员" : "当前身份：普通用户"}</p>
        </div>
        <div className="orb">AI</div>
      </section>

      <section className="cards">
        <article className="card"><span>知识库</span><strong>{kbs ? kbs.length : "—"}</strong><small>我的知识库</small></article>
        <article className="card"><span>文档总数</span><strong>{kbs ? kbs.reduce((n, k) => n + k.document_count, 0) : "—"}</strong><small>全部知识库</small></article>
        <article className="card"><span>问答次数</span><strong>—</strong><small>阶段五接入</small></article>
        <article className="card"><span>模型服务</span><strong>{model?.model ?? "待配置"}</strong><small>{model ? model.provider : "在线 API / Ollama"}</small></article>
      </section>

      <section className="panel">
        <h3>系统运行状态</h3>
        <div className="status-row"><span>前端服务</span><b className="ok">运行中</b></div>
        <div className="status-row">
          <span>后端 API</span>
          {backendOk === null ? <b className="warn">检查中…</b> : backendOk ? <b className="ok">连接正常</b> : <b className="warn">无法连接</b>}
        </div>
        <div className="status-row">
          <span>数据库</span>
          {db === null ? <b className="warn">检查中…</b> : db.status === "ok" ? <b className="ok">已连接</b> : <b className="warn">{db.detail ?? "异常"}</b>}
        </div>
        <div className="status-row">
          <span>pgvector 扩展</span>
          {db?.pgvector === undefined ? <b className="muted">—</b> : db.pgvector ? <b className="ok">已启用</b> : <b className="warn">未启用</b>}
        </div>
      </section>
    </>
  );
}
