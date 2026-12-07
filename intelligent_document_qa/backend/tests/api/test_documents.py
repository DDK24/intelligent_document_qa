import io
import uuid
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import settings
from app.db import SessionLocal
from app.models.knowledge import Document, DocumentChunk
from tests.unit.helpers import make_docx, make_pdf

SAMPLE_TEXT = (
    "知识库系统概述。\n"
    "本系统使用 PostgreSQL 与 pgvector 保存文本向量，并支持语义检索。\n"
    "文档上传后会经过解析、清洗、分块和向量化四个步骤。\n"
) * 12


def make_kb(client, headers, name="资料库"):
    r = client.post("/api/knowledge-bases", headers=headers, json={"name": name, "description": "d"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, headers, kb_id, filename="a.txt", data: bytes | str = SAMPLE_TEXT, ctype="text/plain"):
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return client.post(
        f"/api/knowledge-bases/{kb_id}/documents",
        headers=headers,
        files={"file": (filename, io.BytesIO(raw), ctype)},
    )


def test_kb_crud_and_counts(client, make_user):
    h = make_user("u1")
    kb_id = make_kb(client, h, "A")
    r = client.put(f"/api/knowledge-bases/{kb_id}", headers=h, json={"name": "A2", "description": None})
    assert r.status_code == 200 and r.json()["name"] == "A2" and r.json()["description"] is None
    other = make_kb(client, h, "B")
    assert client.put(f"/api/knowledge-bases/{other}", headers=h, json={"name": "A2"}).status_code == 409

    assert upload(client, h, kb_id).status_code == 201
    kbs = {k["name"]: k for k in client.get("/api/knowledge-bases", headers=h).json()}
    assert kbs["A2"]["document_count"] == 1 and kbs["A2"]["chunk_count"] > 0
    assert kbs["B"]["document_count"] == 0

    assert client.delete(f"/api/knowledge-bases/{kb_id}", headers=h).status_code == 204
    assert client.get(f"/api/knowledge-bases/{kb_id}", headers=h).status_code == 404


def test_upload_text_is_parsed_chunked_and_embedded(client, make_user):
    h = make_user("u2")
    kb_id = make_kb(client, h)
    r = upload(client, h, kb_id, "说明.txt")
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["filename"] == "说明.txt"
    assert doc["status"] == "completed", doc
    assert doc["chunk_count"] >= 2 and doc["char_count"] > 0 and doc["error_message"] is None

    chunks = client.get(f"/api/documents/{doc['id']}/chunks?page_size=100", headers=h).json()
    assert chunks["total"] == doc["chunk_count"]
    assert all(c["has_embedding"] and c["embedding_dim"] == settings.embedding_dim for c in chunks["items"])
    assert [c["chunk_index"] for c in chunks["items"]] == list(range(chunks["total"]))
    assert all(len(c["content"]) <= settings.chunk_size * 1.5 for c in chunks["items"])


def test_pdf_and_docx_upload(client, make_user):
    h = make_user("u3")
    kb_id = make_kb(client, h)
    pdf = upload(client, h, kb_id, "p.pdf", make_pdf(["Vector search with pgvector", "Second page text"]), "application/pdf")
    assert pdf.status_code == 201 and pdf.json()["status"] == "completed", pdf.text
    assert pdf.json()["page_count"] == 2
    chunks = client.get(f"/api/documents/{pdf.json()['id']}/chunks", headers=h).json()["items"]
    assert chunks[0]["page_number"] == 1

    docx = upload(client, h, kb_id, "d.docx",
                  make_docx([("Heading 1", "第一章 概述"), ("Normal", "概述内容。" * 10)]), "application/octet-stream")
    assert docx.status_code == 201 and docx.json()["status"] == "completed", docx.text
    items = client.get(f"/api/documents/{docx.json()['id']}/chunks", headers=h).json()["items"]
    assert items[0]["heading"] == "第一章 概述"


def test_upload_validation(client, make_user, monkeypatch):
    h = make_user("u4")
    kb_id = make_kb(client, h)
    assert upload(client, h, kb_id, "evil.exe", b"MZ").status_code == 400
    assert upload(client, h, kb_id, "noext", b"hello").status_code == 400
    assert upload(client, h, kb_id, "fake.pdf", b"not a pdf at all").status_code == 400
    assert upload(client, h, kb_id, "empty.txt", b"").status_code == 400
    assert upload(client, h, kb_id, "bin.txt", b"abc\x00def").status_code == 400

    monkeypatch.setattr(settings, "max_upload_mb", 0)
    assert upload(client, h, kb_id, "big.txt", "x" * 10).status_code == 413
    monkeypatch.undo()

    # 失败的上传不应留下数据库记录或磁盘文件
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Document.id))) == 0
    uploaded = [p for p in Path(settings.upload_path).rglob("*") if p.is_file()]
    assert uploaded == []


def test_path_traversal_filename_is_neutralized(client, make_user):
    h = make_user("u5")
    kb_id = make_kb(client, h)
    r = upload(client, h, kb_id, "../../../../evil.txt", SAMPLE_TEXT)
    assert r.status_code == 201
    assert r.json()["filename"] == "evil.txt"
    with SessionLocal() as db:
        path = db.scalar(select(Document.file_path))
    assert ".." not in path
    assert (Path(settings.upload_path) / path).is_file()


def test_duplicate_content_rejected(client, make_user):
    h = make_user("u6")
    kb_id = make_kb(client, h)
    assert upload(client, h, kb_id, "a.txt").status_code == 201
    assert upload(client, h, kb_id, "copy.txt").status_code == 409
    other_kb = make_kb(client, h, "另一个库")
    assert upload(client, h, other_kb, "a.txt").status_code == 201  # 不同知识库允许


def test_parse_failure_marks_failed_with_reason(client, make_user):
    h = make_user("u7")
    kb_id = make_kb(client, h)
    r = upload(client, h, kb_id, "broken.pdf", b"%PDF-1.4\nnot really a pdf", "application/pdf")
    assert r.status_code == 201
    doc = r.json()
    assert doc["status"] == "failed" and doc["error_message"]
    assert doc["chunk_count"] == 0
    with SessionLocal() as db:
        assert db.scalar(select(func.count(DocumentChunk.id))) == 0


def test_reindex_replaces_chunks_consistently(client, make_user):
    h = make_user("u8")
    kb_id = make_kb(client, h)
    doc = upload(client, h, kb_id).json()
    before = {c["id"] for c in client.get(f"/api/documents/{doc['id']}/chunks?page_size=100", headers=h).json()["items"]}
    r = client.post(f"/api/documents/{doc['id']}/reindex", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "completed"
    after = {c["id"] for c in client.get(f"/api/documents/{doc['id']}/chunks?page_size=100", headers=h).json()["items"]}
    assert len(after) == len(before) and after.isdisjoint(before)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(DocumentChunk.id))) == len(after)  # 无残留旧块


def test_delete_document_removes_chunks_and_file(client, make_user):
    h = make_user("u9")
    kb_id = make_kb(client, h)
    doc = upload(client, h, kb_id).json()
    with SessionLocal() as db:
        path = Path(settings.upload_path) / db.scalar(select(Document.file_path))
    assert path.is_file()
    assert client.delete(f"/api/documents/{doc['id']}", headers=h).status_code == 204
    assert not path.exists()
    with SessionLocal() as db:
        assert db.scalar(select(func.count(DocumentChunk.id))) == 0
    assert client.get(f"/api/documents/{doc['id']}", headers=h).status_code == 404


def test_delete_kb_cascades_documents_chunks_and_files(client, make_user):
    h = make_user("u10")
    kb_id = make_kb(client, h)
    upload(client, h, kb_id)
    assert client.delete(f"/api/knowledge-bases/{kb_id}", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Document.id))) == 0
        assert db.scalar(select(func.count(DocumentChunk.id))) == 0
    assert [p for p in Path(settings.upload_path).rglob("*") if p.is_file()] == []


def test_download_returns_original_bytes(client, make_user):
    h = make_user("u11")
    kb_id = make_kb(client, h)
    doc = upload(client, h, kb_id, "原文.txt").json()
    r = client.get(f"/api/documents/{doc['id']}/download", headers=h)
    assert r.status_code == 200
    assert r.content == SAMPLE_TEXT.encode("utf-8")


def test_documents_are_isolated_between_users(client, make_user):
    a, b = make_user("alice4"), make_user("bob4")
    kb_id = make_kb(client, a)
    doc = upload(client, a, kb_id).json()
    did = doc["id"]
    for method, url in [
        ("get", f"/api/documents/{did}"),
        ("get", f"/api/documents/{did}/download"),
        ("get", f"/api/documents/{did}/chunks"),
        ("post", f"/api/documents/{did}/reindex"),
        ("delete", f"/api/documents/{did}"),
        ("get", f"/api/knowledge-bases/{kb_id}/documents"),
        ("put", f"/api/knowledge-bases/{kb_id}"),
        ("delete", f"/api/knowledge-bases/{kb_id}"),
    ]:
        kwargs = {"json": {"name": "hack"}} if method == "put" else {}
        r = getattr(client, method)(url, headers=b, **kwargs)
        assert r.status_code == 404, (method, url, r.status_code)
    assert upload(client, b, kb_id, "b.txt").status_code == 404  # 不能向他人知识库上传
    assert client.get(f"/api/documents/{did}", headers=a).status_code == 200  # A 的数据未受影响
    assert client.get(f"/api/documents/{uuid.uuid4()}", headers=a).status_code == 404


def test_endpoints_require_auth(client):
    fake = uuid.uuid4()
    assert client.get(f"/api/documents/{fake}").status_code == 401
    assert client.get(f"/api/documents/{fake}/download").status_code == 401
    assert client.post(f"/api/knowledge-bases/{fake}/documents", files={"file": ("a.txt", b"x")}).status_code == 401


def test_list_documents_filter_and_pagination(client, make_user):
    h = make_user("u12")
    kb_id = make_kb(client, h)
    for i in range(3):
        assert upload(client, h, kb_id, f"f{i}.txt", SAMPLE_TEXT + f"\n编号{i}").status_code == 201
    upload(client, h, kb_id, "bad.pdf", b"%PDF-1.4 nope", "application/pdf")
    page = client.get(f"/api/knowledge-bases/{kb_id}/documents?page_size=2", headers=h).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    failed = client.get(f"/api/knowledge-bases/{kb_id}/documents?status=failed", headers=h).json()
    assert failed["total"] == 1 and failed["items"][0]["filename"] == "bad.pdf"
    found = client.get(f"/api/knowledge-bases/{kb_id}/documents?q=f1", headers=h).json()
    assert found["total"] == 1
