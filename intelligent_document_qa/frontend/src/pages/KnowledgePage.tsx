import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { KnowledgeBaseWithCounts } from "../api/types";
import Modal from "../components/Modal";
import { formatTime } from "../utils";

export default function KnowledgePage({ onOpenDocs }: { onOpenDocs: (kbId: string) => void }) {
  const [items, setItems] = useState<KnowledgeBaseWithCounts[]>([]);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<KnowledgeBaseWithCounts | "new" | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [formError, setFormError] = useState("");

  const load = useCallback(() => {
    api<KnowledgeBaseWithCounts[]>("/api/knowledge-bases")
      .then(setItems)
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  function open(target: KnowledgeBaseWithCounts | "new") {
    setEditing(target);
    setName(target === "new" ? "" : target.name);
    setDesc(target === "new" ? "" : target.description ?? "");
    setFormError("");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      if (editing === "new") await api("/api/knowledge-bases", { body: { name, description: desc || null } });
      else if (editing) await api(`/api/knowledge-bases/${editing.id}`, { method: "PUT", body: { name, description: desc || null } });
      setEditing(null);
      load();
    } catch (e) {
      setFormError(e instanceof Error ? e.message : "保存失败");
    }
  }

  async function remove(kb: KnowledgeBaseWithCounts) {
    if (!window.confirm(`确定删除知识库“${kb.name}”？其中的 ${kb.document_count} 个文档及索引将一并删除，且无法恢复。`)) return;
    try {
      await api(`/api/knowledge-bases/${kb.id}`, { method: "DELETE" });
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败");
    }
  }

  return (
    <>
      <header className="topbar">
        <div><div className="eyebrow">KNOWLEDGE BASES</div><h1>知识库管理</h1><p>知识库是文档组织与检索权限的基本单位。</p></div>
        <button className="btn primary" onClick={() => open("new")}>新建知识库</button>
      </header>
      {error && <div className="form-error">{error}</div>}
      {items.length === 0 && !error && <div className="panel muted">还没有知识库，点击右上角新建一个。</div>}
      <section className="kb-grid">
        {items.map((kb) => (
          <article className="card" key={kb.id}>
            <strong className="kb-name">{kb.name}</strong>
            <small>{kb.description || "暂无描述"}</small>
            <div className="kb-meta">{kb.document_count} 个文档 · {kb.chunk_count} 个分块</div>
            <small>创建于 {formatTime(kb.created_at)}</small>
            <div className="row-actions">
              <button className="btn small" onClick={() => onOpenDocs(kb.id)}>管理文档</button>
              <button className="btn small" onClick={() => open(kb)}>编辑</button>
              <button className="btn small danger" onClick={() => remove(kb)}>删除</button>
            </div>
          </article>
        ))}
      </section>
      {editing && (
        <Modal title={editing === "new" ? "新建知识库" : "编辑知识库"} onClose={() => setEditing(null)}>
          <form onSubmit={save} className="stack">
            <label>名称<input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required /></label>
            <label>描述（可选）<textarea value={desc} onChange={(e) => setDesc(e.target.value)} rows={3} /></label>
            {formError && <div className="form-error">{formError}</div>}
            <button className="btn primary">保存</button>
          </form>
        </Modal>
      )}
    </>
  );
}
