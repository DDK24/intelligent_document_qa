import { useCallback, useEffect, useRef, useState } from "react";
import { api, authHeaders } from "../api/client";
import type { ChunkItem, DocStatus, DocumentItem, KnowledgeBaseWithCounts, Page } from "../api/types";
import Modal from "../components/Modal";
import { formatBytes, formatTime } from "../utils";

const STATUS_LABEL: Record<DocStatus, string> = {
  pending: "待处理", processing: "处理中", completed: "成功", failed: "失败",
};

export default function DocumentsPage({ initialKb }: { initialKb?: string }) {
  const [kbs, setKbs] = useState<KnowledgeBaseWithCounts[]>([]);
  const [kbId, setKbId] = useState(initialKb ?? "");
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [message, setMessage] = useState("");
  const [uploading, setUploading] = useState(false);
  const [chunkDoc, setChunkDoc] = useState<DocumentItem | null>(null);
  const [chunks, setChunks] = useState<ChunkItem[]>([]);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    api<KnowledgeBaseWithCounts[]>("/api/knowledge-bases").then((list) => {
      setKbs(list);
      if (!kbId && list.length > 0) setKbId(list[0].id);
    }).catch((e: Error) => setMessage(e.message));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const load = useCallback(() => {
    if (!kbId) return;
    api<Page<DocumentItem>>(`/api/knowledge-bases/${kbId}/documents?page_size=200`)
      .then((p) => setDocs(p.items))
      .catch((e: Error) => setMessage(e.message));
  }, [kbId]);
  useEffect(load, [load]);

  // 有文档在处理时每 2 秒刷新状态
  const busy = docs.some((d) => d.status === "pending" || d.status === "processing");
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(load, 2000);
    return () => window.clearInterval(timer);
  }, [busy, load]);

  async function onFiles(files: FileList | null) {
    if (!files || !kbId) return;
    setUploading(true);
    const errors: string[] = [];
    for (const file of Array.from(files)) {
      const form = new FormData();
      form.append("file", file);
      try {
        await api(`/api/knowledge-bases/${kbId}/documents`, { form });
      } catch (e) {
        errors.push(`${file.name}：${e instanceof Error ? e.message : "上传失败"}`);
      }
    }
    setMessage(errors.join("\n"));
    setUploading(false);
    if (fileRef.current) fileRef.current.value = "";
    load();
  }

  async function download(doc: DocumentItem) {
    const res = await fetch(`/api/documents/${doc.id}/download`, { headers: authHeaders() });
    if (!res.ok) { setMessage("下载失败"); return; }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function reindex(doc: DocumentItem) {
    try { await api(`/api/documents/${doc.id}/reindex`, { method: "POST" }); load(); }
    catch (e) { setMessage(e instanceof Error ? e.message : "操作失败"); }
  }

  async function remove(doc: DocumentItem) {
    if (!window.confirm(`确定删除“${doc.filename}”？`)) return;
    try { await api(`/api/documents/${doc.id}`, { method: "DELETE" }); load(); }
    catch (e) { setMessage(e instanceof Error ? e.message : "删除失败"); }
  }

  async function showChunks(doc: DocumentItem) {
    setChunkDoc(doc);
    setChunks([]);
    try {
      const p = await api<Page<ChunkItem>>(`/api/documents/${doc.id}/chunks?page_size=100`);
      setChunks(p.items);
    } catch (e) { setMessage(e instanceof Error ? e.message : "加载失败"); }
  }

  return (
    <>
      <header className="topbar">
        <div><div className="eyebrow">DOCUMENTS</div><h1>文档管理</h1><p>支持 PDF、Word（doc/docx）、Excel（xls/xlsx）、PPT（ppt/pptx）、TXT、Markdown、CSV、JSON、HTML，以及图片（PNG/JPG 等，自动 OCR 识别）。单文件不超过服务端限制。</p></div>
      </header>
      <section className="panel toolbar">
        <select value={kbId} onChange={(e) => setKbId(e.target.value)}>
          {kbs.length === 0 && <option value="">请先创建知识库</option>}
          {kbs.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
        </select>
        <input ref={fileRef} type="file" multiple
          accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.log,.md,.csv,.json,.html,.htm,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.webp"
          disabled={!kbId || uploading}
          onChange={(e) => onFiles(e.target.files)} />
        {uploading && <span className="muted">上传中…</span>}
      </section>
      {message && <div className="form-error pre">{message}</div>}
      <section className="panel table-wrap">
        <table>
          <thead><tr><th>文件名</th><th>大小</th><th>状态</th><th>分块</th><th>上传时间</th><th>操作</th></tr></thead>
          <tbody>
            {docs.length === 0 && <tr><td colSpan={6} className="muted">暂无文档</td></tr>}
            {docs.map((d) => (
              <tr key={d.id}>
                <td>{d.filename}{d.error_message && <div className="err-text">{d.error_message}</div>}</td>
                <td>{formatBytes(d.file_size)}</td>
                <td><span className={`badge ${d.status}`}>{STATUS_LABEL[d.status]}</span></td>
                <td>{d.chunk_count}</td>
                <td>{formatTime(d.created_at)}</td>
                <td className="row-actions">
                  {d.status === "completed" && <button className="btn small" onClick={() => showChunks(d)}>分块</button>}
                  <button className="btn small" onClick={() => download(d)}>下载</button>
                  {(d.status === "completed" || d.status === "failed") && <button className="btn small" onClick={() => reindex(d)}>重新索引</button>}
                  <button className="btn small danger" onClick={() => remove(d)}>删除</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {chunkDoc && (
        <Modal title={`分块：${chunkDoc.filename}`} wide onClose={() => setChunkDoc(null)}>
          {chunks.length === 0 ? <p className="muted">加载中…</p> : chunks.map((c) => (
            <div className="chunk" key={c.id}>
              <div className="chunk-head">
                #{c.chunk_index + 1} · {c.char_count} 字
                {c.page_number !== null && ` · 第 ${c.page_number}${c.page_end && c.page_end !== c.page_number ? `-${c.page_end}` : ""} 页`}
                {c.has_embedding && ` · 向量 ${c.embedding_dim} 维`}
                {c.source === "ocr" && (
                  <span className="badge processing" style={{ marginLeft: 8 }}>
                    OCR{c.ocr_confidence ? ` ${Math.round(c.ocr_confidence * 100)}%` : ""}
                  </span>
                )}
              </div>
              <div className="chunk-body">{c.content}</div>
            </div>
          ))}
        </Modal>
      )}
    </>
  );
}
