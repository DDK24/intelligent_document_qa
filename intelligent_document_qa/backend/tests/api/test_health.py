"""健康检查接口的语义测试：GET 只读、强制探测走 POST 且限频、数据库故障返回 503。"""


def test_health_db_ok(client):
    r = client.get("/health/db")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["pgvector"] is True


def test_health_db_returns_503_when_database_unavailable(client, monkeypatch):
    import app.main as main

    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(main, "check_database", boom)
    r = client.get("/health/db")
    assert r.status_code == 503
    assert r.json()["status"] == "error"


def test_system_health_requires_admin(client, make_user, make_admin):
    """运行状态会暴露数据库版本、模型名称与磁盘信息，必须鉴权。"""
    user, admin = make_user("hz1"), make_admin()
    assert client.get("/health/system").status_code == 401
    assert client.get("/health/system", headers=user).status_code == 403
    assert client.post("/health/system/refresh").status_code == 401
    assert client.post("/health/system/refresh", headers=user).status_code == 403
    r = client.get("/health/system", headers=admin)
    assert r.status_code == 200
    body = r.json()
    assert body["overall"] in ("ok", "degraded", "error")
    assert {s["key"] for s in body["services"]} >= {"backend", "database", "pgvector"}


def test_health_get_does_not_probe_remote_services(client, make_admin):
    """GET 是只读的：没有缓存时远程依赖显示「尚未检测」，不触发真实模型调用。"""
    from app.services import health

    health._CACHE.clear()
    admin = make_admin()
    body = client.get("/health/system", headers=admin).json()
    by_key = {s["key"]: s for s in body["services"]}
    assert by_key["embedding"]["status"] == "warn"
    assert "尚未检测" in by_key["embedding"]["detail"]
    assert by_key["llm"]["status"] == "warn"
    assert by_key["database"]["status"] == "ok"  # 本地检查照常执行


def test_system_health_refresh_is_rate_limited(client, make_admin):
    admin = make_admin()
    codes = [client.post("/health/system/refresh", headers=admin).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200]
    assert codes[3] == 429  # 强制刷新会真实调用模型，按用户限频


def test_refresh_result_is_served_by_get(client, make_admin):
    """强制刷新后的结果会被 GET 读到（命中缓存，不再探测）。"""
    admin = make_admin()
    assert client.post("/health/system/refresh", headers=admin).status_code == 200
    body = client.get("/health/system", headers=admin).json()
    by_key = {s["key"]: s for s in body["services"]}
    assert by_key["embedding"]["status"] in ("ok", "warn", "down")
    assert "尚未检测" not in by_key["embedding"]["detail"]
