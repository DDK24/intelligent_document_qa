import { useEffect, useState } from "react";

type Health = { status: string; service?: string };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/health")
      .then((response) => {
        if (!response.ok) throw new Error("后端返回异常状态");
        return response.json();
      })
      .then(setHealth)
      .catch((err: Error) => setError(err.message));
  }, []);

  return (
    <main className="shell">
      <aside className="sidebar">
        <div className="brand">知库 · AI</div>
        <div className="nav active">系统概览</div>
        <div className="nav">知识库管理</div>
        <div className="nav">文档管理</div>
        <div className="nav">智能问答</div>
        <div className="nav">模型设置</div>
        <div className="nav">系统管理</div>
        <div className="sidebar-note">毕业设计项目 · 本地开发版</div>
      </aside>

      <section className="content">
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
            <h2>欢迎使用智能知识工作台</h2>
            <p>阶段一：前后端工程骨架已建立，下一步接入用户、文档和 RAG 服务。</p>
          </div>
          <div className="orb">AI</div>
        </section>

        <section className="cards">
          <article className="card"><span>知识库</span><strong>—</strong><small>等待接入</small></article>
          <article className="card"><span>文档总数</span><strong>—</strong><small>等待接入</small></article>
          <article className="card"><span>问答次数</span><strong>—</strong><small>等待接入</small></article>
          <article className="card"><span>模型服务</span><strong>待配置</strong><small>在线 API / Ollama</small></article>
        </section>

        <section className="panel">
          <h3>系统运行状态</h3>
          <div className="status-row">
            <span>前端服务</span><b className="ok">运行中</b>
          </div>
          <div className="status-row">
            <span>后端 API</span>
            {health ? <b className="ok">连接正常</b> : <b className="warn">{error || "检查中…"}</b>}
          </div>
          <div className="status-row">
            <span>数据库</span><b className="muted">请访问 /health/db 检查</b>
          </div>
          <div className="status-row">
            <span>AI 模型</span><b className="muted">下一阶段配置</b>
          </div>
        </section>
      </section>
    </main>
  );
}
