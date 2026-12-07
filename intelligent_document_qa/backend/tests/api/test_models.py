from sqlalchemy import select

from app.db import SessionLocal
from app.models.system import ModelConfig, OperationLog
from tests.api.test_chat import setup_kb


def body(**kw):
    base = {"name": "演示", "provider": "fake", "model_name": "demo-1"}
    base.update(kw)
    return base


def test_only_admin_can_manage_models(client, make_user, make_admin):
    user, admin = make_user("m1"), make_admin()
    assert client.get("/api/models", headers=user).status_code == 403
    assert client.post("/api/models", headers=user, json=body()).status_code == 403
    assert client.get("/api/models", headers=admin).status_code == 200
    assert client.get("/api/models/active", headers=user).status_code == 200  # 普通用户可看当前模式


def test_api_key_encrypted_masked_and_never_returned(client, make_admin):
    admin = make_admin()
    r = client.post("/api/models", headers=admin, json=body(provider="openai", base_url="https://api.example.com/v1",
                                                            model_name="gpt-x", api_key="sk-supersecret1234"))
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["has_api_key"] and out["api_key_masked"] == "****1234"
    assert "sk-supersecret1234" not in r.text
    with SessionLocal() as db:
        cfg = db.scalar(select(ModelConfig))
        assert "supersecret" not in cfg.api_key_encrypted
        logs = " ".join(str(l.detail) for l in db.scalars(select(OperationLog)))
        assert "supersecret" not in logs

    # 不传 api_key 保持原值；传空字符串清除
    r = client.put(f"/api/models/{out['id']}", headers=admin, json=body(provider="openai", base_url="https://api.example.com/v1", model_name="gpt-y"))
    assert r.json()["has_api_key"] and r.json()["model_name"] == "gpt-y"
    r = client.put(f"/api/models/{out['id']}", headers=admin, json=body(provider="openai", base_url="https://api.example.com/v1", model_name="gpt-y", api_key=""))
    assert not r.json()["has_api_key"]


def test_validation(client, make_admin):
    admin = make_admin()
    assert client.post("/api/models", headers=admin, json=body(provider="openai")).status_code == 422  # 缺 base_url
    assert client.post("/api/models", headers=admin, json=body(provider="bogus")).status_code == 422
    assert client.post("/api/models", headers=admin, json=body(base_url="ftp://x")).status_code == 422
    assert client.post("/api/models", headers=admin, json=body(temperature=5)).status_code == 422


def test_activate_switches_exclusively_and_drives_chat(client, make_admin):
    admin = make_admin()
    kb = setup_kb(client, admin)
    a = client.post("/api/models", headers=admin, json=body(name="A", model_name="model-a")).json()
    b = client.post("/api/models", headers=admin, json=body(name="B", model_name="model-b")).json()

    assert client.post(f"/api/models/{a['id']}/activate", headers=admin).json()["is_active"]
    ask = {"knowledge_base_id": kb, "question": "pgvector 向量检索", "threshold": -1}
    assert client.post("/api/chat", headers=admin, json=ask).json()["model"] == "fake:model-a"

    client.post(f"/api/models/{b['id']}/activate", headers=admin)
    listing = {m["name"]: m["is_active"] for m in client.get("/api/models", headers=admin).json()}
    assert listing == {"A": False, "B": True}
    assert client.post("/api/chat", headers=admin, json=ask).json()["model"] == "fake:model-b"  # 无需改业务代码
    assert client.get("/api/models/active", headers=admin).json()["model"] == "model-b"

    client.post("/api/models/deactivate", headers=admin)
    assert client.get("/api/models/active", headers=admin).json()["source"] == "environment"
    assert client.post("/api/chat", headers=admin, json=ask).json()["model"] == "fake:extractive-demo"


def test_connection_test_reports_failure_clearly(client, make_admin):
    admin = make_admin()
    ok = client.post("/api/models", headers=admin, json=body()).json()
    assert client.post(f"/api/models/{ok['id']}/test", headers=admin).json()["ok"] is True
    bad = client.post("/api/models", headers=admin, json=body(name="bad", provider="ollama", base_url="http://127.0.0.1:1", model_name="x")).json()
    result = client.post(f"/api/models/{bad['id']}/test", headers=admin).json()
    assert result["ok"] is False and "Ollama" in result["error"]


def test_unavailable_model_gives_clear_error_not_500(client, make_admin):
    admin = make_admin()
    kb = setup_kb(client, admin)
    bad = client.post("/api/models", headers=admin, json=body(provider="ollama", base_url="http://127.0.0.1:1", model_name="x")).json()
    client.post(f"/api/models/{bad['id']}/activate", headers=admin)
    r = client.post("/api/chat", headers=admin, json={"knowledge_base_id": kb, "question": "pgvector 向量检索", "threshold": -1})
    assert r.status_code == 502 and "Ollama" in r.json()["detail"]
    with SessionLocal() as db:
        assert any(l.action == "llm_error" and not l.success for l in db.scalars(select(OperationLog)))


def test_embedding_info(client, make_user):
    h = make_user("m2")
    info = client.get("/api/models/embedding", headers=h).json()
    assert info["provider"] == "hash" and info["dim"] == 256
