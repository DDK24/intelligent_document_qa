import io
import json

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models.chat import Message, MessageSource
from tests.api.test_documents import make_kb, upload

DB_DOC = "PostgreSQL 数据库配合 pgvector 扩展可以保存文本向量并执行向量检索。\n向量检索使用余弦距离衡量语义相似度。\n" * 6
FOOD_DOC = "红烧肉的做法：先焯水再炒糖色，加入酱油和料酒，小火慢炖一小时。\n煲汤时要注意火候和调味。\n" * 6


def setup_kb(client, headers):
    kb = make_kb(client, headers)
    assert upload(client, headers, kb, "db.txt", DB_DOC).status_code == 201
    assert upload(client, headers, kb, "food.txt", FOOD_DOC).status_code == 201
    return kb


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = block.split("\n")
        events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events


def test_chat_returns_answer_with_sources_and_persists(client, make_user):
    h = make_user("c1")
    kb = setup_kb(client, h)
    r = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "pgvector 如何做向量检索？", "threshold": -1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"] and body["model"] == "fake:extractive-demo"
    assert body["sources"][0]["filename"] == "db.txt"  # 相关文档排第一
    assert body["sources"][0]["rank"] == 1
    assert "retrieval_ms" in body["timings"]

    detail = client.get(f"/api/conversations/{body['conversation_id']}", headers=h).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assistant = detail["messages"][1]
    assert assistant["status"] == "ok" and len(assistant["sources"]) == len(body["sources"])
    assert detail["title"].startswith("pgvector")


def test_no_evidence_does_not_call_llm_and_has_no_sources(client, make_user):
    h = make_user("c2")
    kb = setup_kb(client, h)
    r = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "量子色动力学", "threshold": 0.99})
    assert r.status_code == 200
    body = r.json()
    assert "无法确认" in body["answer"] and body["sources"] == [] and body["model"] is None


def test_multi_turn_reuses_conversation(client, make_user):
    h = make_user("c3")
    kb = setup_kb(client, h)
    first = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "什么是向量检索？", "threshold": -1}).json()
    second = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "怎么衡量？", "threshold": -1,
                                                       "conversation_id": first["conversation_id"]}).json()
    assert second["conversation_id"] == first["conversation_id"]
    detail = client.get(f"/api/conversations/{first['conversation_id']}", headers=h).json()
    assert len(detail["messages"]) == 4
    assert len(client.get("/api/conversations", headers=h).json()) == 1


def test_stream_event_protocol_and_persistence(client, make_user):
    h = make_user("c4")
    kb = setup_kb(client, h)
    with client.stream("POST", "/api/chat/stream", headers=h,
                       json={"knowledge_base_id": kb, "question": "pgvector 向量检索", "threshold": -1}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        text = "".join(r.iter_text())
    events = parse_sse(text)
    names = [e for e, _ in events]
    assert names[0] == "meta" and names[1] == "sources" and names[-1] == "done"
    assert names.count("token") > 1
    streamed = "".join(d["text"] for e, d in events if e == "token")
    done = events[-1][1]
    with SessionLocal() as db:
        saved = db.get(Message, done["message_id"])
        assert saved.content == streamed and saved.status == "ok"
        assert db.scalar(select(func.count(MessageSource.id)).where(MessageSource.message_id == saved.id)) >= 1


def test_chat_isolation(client, make_user):
    a, b = make_user("ca"), make_user("cb")
    kb = setup_kb(client, a)
    assert client.post("/api/chat", headers=b, json={"knowledge_base_id": kb, "question": "向量"}).status_code == 404
    assert client.post("/api/chat/stream", headers=b, json={"knowledge_base_id": kb, "question": "向量"}).status_code == 404
    assert client.post("/api/retrieval/search", headers=b, json={"knowledge_base_id": kb, "query": "向量"}).status_code == 404

    conv = client.post("/api/chat", headers=a, json={"knowledge_base_id": kb, "question": "向量", "threshold": -1}).json()["conversation_id"]
    kb_b = make_kb(client, b, "b-kb")
    assert client.get(f"/api/conversations/{conv}", headers=b).status_code == 404
    assert client.delete(f"/api/conversations/{conv}", headers=b).status_code == 404
    assert client.patch(f"/api/conversations/{conv}", headers=b, json={"title": "x"}).status_code == 404
    assert client.post("/api/chat", headers=b, json={"knowledge_base_id": kb_b, "question": "q", "conversation_id": conv}).status_code == 404
    assert client.get("/api/conversations", headers=b).json() == []


def test_retrieval_never_returns_other_users_chunks(client, make_user):
    a, b = make_user("ra"), make_user("rb")
    setup_kb(client, a)
    kb_b = make_kb(client, b, "empty")
    r = client.post("/api/retrieval/search", headers=b, json={"knowledge_base_id": kb_b, "query": "pgvector 向量检索", "threshold": -1})
    assert r.status_code == 200 and r.json() == []


def test_conversation_rename_and_delete(client, make_user):
    h = make_user("c5")
    kb = setup_kb(client, h)
    cid = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "向量", "threshold": -1}).json()["conversation_id"]
    assert client.patch(f"/api/conversations/{cid}", headers=h, json={"title": "新标题"}).json()["title"] == "新标题"
    assert client.delete(f"/api/conversations/{cid}", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Message.id))) == 0
    assert client.get(f"/api/conversations/{cid}", headers=h).status_code == 404


def test_sources_survive_reindex(client, make_user):
    h = make_user("c6")
    kb = setup_kb(client, h)
    body = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "pgvector 向量检索", "threshold": -1}).json()
    doc_id = body["sources"][0]["document_id"]
    client.post(f"/api/documents/{doc_id}/reindex", headers=h)  # 旧分块被替换
    detail = client.get(f"/api/conversations/{body['conversation_id']}", headers=h).json()
    src = detail["messages"][1]["sources"][0]
    assert src["filename"] == "db.txt" and src["snippet"]  # 快照仍在
    assert src["chunk_id"] is None  # 外键置空，不会报错


def test_validation(client, make_user):
    h = make_user("c7")
    kb = make_kb(client, h)
    assert client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "   "}).status_code == 422
    assert client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "q", "top_k": 0}).status_code == 422
    assert client.post("/api/chat", json={"knowledge_base_id": kb, "question": "q"}).status_code == 401


def test_embedding_failure_is_reported_as_error(client, make_user, monkeypatch):
    h = make_user("c8")
    kb = setup_kb(client, h)
    from app.ai.embeddings import EmbeddingError
    import app.services.retrieval as retrieval

    def boom(*a, **k):
        raise EmbeddingError("向量化服务不可用")

    monkeypatch.setattr(retrieval, "vector_search", boom)
    r = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "向量"})
    assert r.status_code == 502 and "向量化服务不可用" in r.json()["detail"]
    with client.stream("POST", "/api/chat/stream", headers=h, json={"knowledge_base_id": kb, "question": "向量"}) as s:
        events = parse_sse("".join(s.iter_text()))
    assert events[-1][0] == "error"
