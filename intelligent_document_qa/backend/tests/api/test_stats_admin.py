from tests.api.test_chat import setup_kb
from tests.api.test_documents import make_kb, upload


def ask(client, h, kb, q="pgvector 向量检索"):
    r = client.post("/api/chat", headers=h, json={"knowledge_base_id": kb, "question": q, "threshold": -1})
    assert r.status_code == 200, r.text
    return r.json()


def test_my_stats_counts_only_own_data(client, make_user):
    a, b = make_user("sa"), make_user("sb")
    kb = setup_kb(client, a)
    ask(client, a, kb)
    make_kb(client, b, "b-kb")
    mine = client.get("/api/stats/me", headers=a).json()
    assert mine == {"knowledge_bases": 1, "documents": 2, "qa_count": 1, "conversations": 1}
    other = client.get("/api/stats/me", headers=b).json()
    assert other == {"knowledge_bases": 1, "documents": 0, "qa_count": 0, "conversations": 0}
    assert client.get("/api/stats/me").status_code == 401


def test_admin_stats_permission_and_numbers(client, make_user, make_admin):
    user, admin = make_user("su"), make_admin()
    assert client.get("/api/admin/stats", headers=user).status_code == 403
    assert client.get("/api/admin/logs", headers=user).status_code == 403
    assert client.get("/api/admin/system", headers=user).status_code == 403

    empty = client.get("/api/admin/stats", headers=admin).json()
    assert empty["documents"]["parse_success_rate"] is None  # 无数据时不编造 0 或 100%
    assert empty["qa"]["total"] == 0 and empty["qa"]["latency_total"]["p95_ms"] is None

    kb = setup_kb(client, user)
    upload(client, user, kb, "bad.pdf", b"%PDF-1.4 broken", "application/pdf")
    a1 = ask(client, user, kb)
    ask(client, user, kb, "红烧肉怎么做")
    s = client.get("/api/admin/stats", headers=admin).json()
    assert s["users"] == {"total": 2, "active": 2, "admins": 1}
    assert s["knowledge_bases"] == 1
    assert s["documents"]["total"] == 3
    assert s["documents"]["by_status"] == {"completed": 2, "failed": 1}
    assert s["documents"]["parse_success_rate"] == round(2 / 3, 4)
    assert s["chunks"] > 0
    assert s["qa"]["total"] == 2 and s["qa"]["errors"] == 0
    assert len(s["qa"]["per_day"]) == 7 and s["qa"]["per_day"][-1]["count"] == 2
    lat = s["qa"]["latency_total"]
    assert lat["samples"] == 2 and lat["p95_ms"] >= lat["p50_ms"] >= 0
    assert any(e["action"] == "document_process" for e in s["recent_errors"])

    client.post(f"/api/messages/{a1['message_id']}/feedback", headers=user, json={"rating": 1})
    assert client.get("/api/admin/stats", headers=admin).json()["feedback"] == {"up": 1, "down": 0}


def test_feedback_rules(client, make_user):
    a, b = make_user("fa"), make_user("fb")
    kb = setup_kb(client, a)
    ans = ask(client, a, kb)
    mid = ans["message_id"]
    assert client.post(f"/api/messages/{mid}/feedback", headers=a, json={"rating": 0}).status_code == 422
    assert client.post(f"/api/messages/{mid}/feedback", headers=a, json={"rating": 5}).status_code == 422
    assert client.post(f"/api/messages/{mid}/feedback", headers=a, json={"rating": 1, "comment": "有用"}).json()["rating"] == 1
    # 重复提交覆盖，不新增
    assert client.post(f"/api/messages/{mid}/feedback", headers=a, json={"rating": -1}).json()["rating"] == -1
    assert client.post(f"/api/messages/{mid}/feedback", headers=b, json={"rating": 1}).status_code == 404  # 不能评价他人的回答
    detail = client.get(f"/api/conversations/{ans['conversation_id']}", headers=a).json()
    user_msg_id = detail["messages"][0]["id"]
    assert client.post(f"/api/messages/{user_msg_id}/feedback", headers=a, json={"rating": 1}).status_code == 404  # 只能评价 AI 回答


def test_admin_logs_filtering_and_pagination(client, make_user, make_admin):
    admin = make_admin()
    make_user("lg1")
    client.post("/api/auth/login", json={"username": "lg1", "password": "bad-password1"})
    all_logs = client.get("/api/admin/logs?page_size=2", headers=admin).json()
    assert all_logs["total"] >= 4 and len(all_logs["items"]) == 2
    assert all_logs["items"][0]["id"] > all_logs["items"][1]["id"]  # 新的在前
    failed = client.get("/api/admin/logs?action=login&success=false", headers=admin).json()
    assert failed["total"] == 1 and failed["items"][0]["username"] == "lg1"
    assert client.get("/api/admin/logs?username=lg1", headers=admin).json()["total"] >= 2
    assert "password" not in str(all_logs).lower() or "bad-password1" not in str(all_logs)


def test_admin_system_info(client, make_admin):
    admin = make_admin()
    info = client.get("/api/admin/system", headers=admin).json()
    assert info["database"] == "connected" and info["pgvector_version"]
    assert info["embedding"]["dim"] == 256
    assert info["retrieval"]["mode"] in ("vector", "keyword", "hybrid")
    assert info["upload_bytes"] >= 0 and info["disk_free_bytes"] > 0


def test_system_health_requires_admin(client, make_user, make_admin):
    """运行状态会暴露数据库版本、模型名称并触发真实模型调用，必须鉴权。"""
    user, admin = make_user("hz1"), make_admin()
    assert client.get("/health/system").status_code == 401
    assert client.get("/health/system", headers=user).status_code == 403
    r = client.get("/health/system", headers=admin)
    assert r.status_code == 200
    body = r.json()
    assert body["overall"] in ("ok", "degraded", "error")
    assert {s["key"] for s in body["services"]} >= {"backend", "database", "pgvector"}


def test_system_health_refresh_is_rate_limited(client, make_admin):
    admin = make_admin()
    codes = [client.get("/health/system?refresh=true", headers=admin).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429  # 强制刷新会真实调用模型，按用户限频
