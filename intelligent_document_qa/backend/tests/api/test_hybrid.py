from sqlalchemy import select, text

from app.db import SessionLocal
from app.models.knowledge import DocumentChunk
from tests.api.test_chat import DB_DOC, FOOD_DOC
from tests.api.test_documents import make_kb, upload

ERR_DOC = "故障排查手册：当系统出现错误码 ERR-40417 时，需要重启索引服务并检查磁盘空间。\n其他情况请联系管理员。\n" * 4


def setup(client, headers):
    kb = make_kb(client, headers)
    for name, body in (("db.txt", DB_DOC), ("food.txt", FOOD_DOC), ("err.txt", ERR_DOC)):
        assert upload(client, headers, kb, name, body).status_code == 201
    return kb


def search(client, h, kb, query, **kw):
    r = client.post("/api/retrieval/search", headers=h, json={"knowledge_base_id": kb, "query": query, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_search_text_and_tsv_populated_on_ingest(client, make_user):
    h = make_user("h0")
    setup(client, h)
    with SessionLocal() as db:
        chunks = db.scalars(select(DocumentChunk)).all()
        assert chunks and all(c.search_text and c.search_text.isascii() for c in chunks)
        n = db.execute(text("SELECT count(*) FROM document_chunks WHERE search_tsv IS NOT NULL")).scalar()
        assert n == len(chunks)


def test_keyword_mode_finds_exact_identifier(client, make_user):
    h = make_user("h1")
    kb = setup(client, h)
    hits = search(client, h, kb, "错误码 ERR-40417", mode="keyword")
    assert hits and hits[0]["filename"] == "err.txt"
    assert hits[0]["keyword_score"] == 1.0 and hits[0]["vector_score"] is None


def test_vector_mode_has_vector_scores(client, make_user):
    h = make_user("h2")
    kb = setup(client, h)
    hits = search(client, h, kb, "pgvector 向量检索原理", mode="vector", threshold=-1)
    assert hits[0]["filename"] == "db.txt"
    assert all(h["vector_score"] is not None and h["keyword_score"] is None for h in hits)


def test_hybrid_combines_and_ranks_exact_match_first(client, make_user):
    h = make_user("h3")
    kb = setup(client, h)
    hits = search(client, h, kb, "错误码 ERR-40417", mode="hybrid", threshold=-1)
    assert hits[0]["filename"] == "err.txt"
    assert hits[0]["keyword_score"] is not None  # 关键词路命中
    # 同一个块不会重复出现
    ids = [x["chunk_id"] for x in hits]
    assert len(ids) == len(set(ids))


def test_hybrid_keeps_keyword_only_hit_even_if_vector_below_threshold(client, make_user):
    h = make_user("h4")
    kb = setup(client, h)
    hits = search(client, h, kb, "错误码 ERR-40417", mode="hybrid", threshold=0.999)
    assert any(x["filename"] == "err.txt" for x in hits)  # 向量阈值极高，仍由关键词路保留


def test_irrelevant_query_returns_nothing_in_keyword_mode(client, make_user):
    h = make_user("h5")
    kb = setup(client, h)
    assert search(client, h, kb, "量子色动力学格点计算", mode="keyword") == []
    assert search(client, h, kb, "quantum chromodynamics", mode="hybrid", threshold=0.9) == []


def test_malicious_query_text_is_safe(client, make_user):
    h = make_user("h6")
    kb = setup(client, h)
    for q in ["'; DROP TABLE users; --", "a | b & !c :* (d)", "\\x00 \"quoted\" 'single'", "!!!", "，。"]:
        search(client, h, kb, q, mode="hybrid")
    assert client.get("/api/auth/me", headers=h).status_code == 200  # users 表仍在


def test_invalid_mode_rejected(client, make_user):
    h = make_user("h7")
    kb = setup(client, h)
    r = client.post("/api/retrieval/search", headers=h, json={"knowledge_base_id": kb, "query": "x", "mode": "magic"})
    assert r.status_code == 422


def test_chat_accepts_mode_and_records_it(client, make_user):
    h = make_user("h8")
    kb = setup(client, h)
    r = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": "错误码 ERR-40417 怎么办",
                                                  "mode": "keyword"})
    assert r.status_code == 200, r.text
    assert r.json()["timings"]["mode"] == "keyword"
    assert r.json()["sources"][0]["filename"] == "err.txt"


def test_hybrid_isolation(client, make_user):
    a, b = make_user("ha"), make_user("hb")
    setup(client, a)
    kb_b = make_kb(client, b, "b")
    assert search(client, b, kb_b, "错误码 ERR-40417", mode="hybrid", threshold=-1) == []
    assert search(client, b, kb_b, "错误码 ERR-40417", mode="keyword") == []


FILENAME_ONLY_DOC = "本文件正文介绍端侧神经网络结构，正文里不出现标题里的词。\n" * 3


def test_keyword_mode_matches_filename(client, make_user):
    """用户常用文件名指代文档，正文不含该词时也必须能被召回。"""
    h = make_user("h9")
    kb = make_kb(client, h)
    assert upload(client, h, kb, "专利.txt", FILENAME_ONLY_DOC).status_code == 201
    hits = search(client, h, kb, "我的专利", mode="keyword")
    assert hits and hits[0]["filename"] == "专利.txt"
    assert hits[0]["keyword_score"] == 1.0


def test_keyword_mode_still_rejects_unrelated_query(client, make_user):
    h = make_user("h10")
    kb = make_kb(client, h)
    assert upload(client, h, kb, "专利.txt", FILENAME_ONLY_DOC).status_code == 201
    assert search(client, h, kb, "财务报表", mode="keyword") == []
