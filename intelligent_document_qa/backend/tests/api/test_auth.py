import uuid

from sqlalchemy import select

from app.db import SessionLocal
from app.models.system import OperationLog
from app.models.user import User
from tests.api.conftest import login_headers, register


def test_register_login_me(client):
    r = register(client, "alice", email="Alice@Example.com")
    assert r.status_code == 201
    body = r.json()
    assert body["username"] == "alice" and body["role"] == "user"
    assert body["email"] == "alice@example.com"  # 统一小写
    assert "password" not in body and "password_hash" not in body

    headers = login_headers(client, "alice")
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["username"] == "alice"

    # 邮箱登录
    r = client.post("/api/auth/login", json={"username": "ALICE@example.com", "password": "Passw0rd123"})
    assert r.status_code == 200


def test_password_not_stored_in_plaintext(client):
    register(client, "bob", password="Secret123abc")
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.username == "bob"))
        assert "Secret123abc" not in u.password_hash
        assert u.password_hash.startswith("scrypt$")


def test_register_validation_and_conflicts(client):
    assert register(client, "carol").status_code == 201
    assert register(client, "carol").status_code == 409
    assert register(client, "dave", email="x@y.com").status_code == 201
    assert register(client, "erin", email="x@y.com").status_code == 409
    assert register(client, "frank", password="short1").status_code == 422
    assert register(client, "gina", password="onlyletters").status_code == 422
    assert register(client, "a b").status_code == 422
    assert register(client, "x").status_code == 422


def test_login_failures(client):
    register(client, "heidi")
    r = client.post("/api/auth/login", json={"username": "heidi", "password": "WrongPass123"})
    assert r.status_code == 401
    r = client.post("/api/auth/login", json={"username": "nobody", "password": "WrongPass123"})
    assert r.status_code == 401
    assert r.json()["detail"] == "用户名或密码错误"  # 不区分用户是否存在


def test_login_rate_limit(client):
    register(client, "ivan")
    codes = [
        client.post("/api/auth/login", json={"username": "ivan", "password": "Bad12345x"}).status_code
        for _ in range(6)
    ]
    assert codes[:5] == [401] * 5
    assert codes[5] == 429
    # 即使密码正确，锁定期内也被拒绝
    assert client.post("/api/auth/login", json={"username": "ivan", "password": "Passw0rd123"}).status_code == 429


def test_protected_endpoints_require_valid_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/knowledge-bases").status_code == 401
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert client.get("/api/auth/me", headers=bad).status_code == 401
    assert client.get("/api/admin/users", headers=bad).status_code == 401


def test_swagger_form_login(client):
    register(client, "judy")
    r = client.post("/api/auth/token", data={"username": "judy", "password": "Passw0rd123"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_change_password_invalidates_old_token(client):
    register(client, "kate")
    old = login_headers(client, "kate")
    r = client.post("/api/auth/change-password", headers=old,
                    json={"old_password": "Wrong12345", "new_password": "NewPass12345"})
    assert r.status_code == 400
    r = client.post("/api/auth/change-password", headers=old,
                    json={"old_password": "Passw0rd123", "new_password": "NewPass12345"})
    assert r.status_code == 204
    assert client.get("/api/auth/me", headers=old).status_code == 401  # 旧令牌失效
    assert client.post("/api/auth/login", json={"username": "kate", "password": "Passw0rd123"}).status_code == 401
    assert login_headers(client, "kate", "NewPass12345")


def test_disabled_user_loses_access(client, make_admin, make_user):
    admin = make_admin()
    user_headers = make_user("leo")
    uid = client.get("/api/auth/me", headers=user_headers).json()["id"]
    r = client.patch(f"/api/admin/users/{uid}", headers=admin, json={"is_active": False})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401
    assert client.post("/api/auth/login", json={"username": "leo", "password": "Passw0rd123"}).status_code == 401


def test_admin_permissions(client, make_admin, make_user):
    user = make_user("mallory")
    admin = make_admin()
    assert client.get("/api/admin/users", headers=user).status_code == 403
    r = client.get("/api/admin/users", headers=admin)
    assert r.status_code == 200 and r.json()["total"] == 2
    assert client.get("/api/admin/users?q=mall", headers=admin).json()["total"] == 1

    me = client.get("/api/auth/me", headers=admin).json()
    # 管理员不能禁用自己/降级自己
    assert client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"is_active": False}).status_code == 400
    assert client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"role": "user"}).status_code == 400
    assert client.patch(f"/api/admin/users/{uuid.uuid4()}", headers=admin, json={"role": "admin"}).status_code == 404
    assert client.patch(f"/api/admin/users/{me['id']}", headers=admin, json={"role": "root"}).status_code == 422


def test_audit_log_written_without_secrets(client):
    register(client, "nina")
    login_headers(client, "nina")
    client.post("/api/auth/login", json={"username": "nina", "password": "Bad12345x"})
    with SessionLocal() as db:
        logs = db.scalars(select(OperationLog).order_by(OperationLog.id)).all()
        actions = [(l.action, l.success) for l in logs]
        assert ("register", True) in actions
        assert ("login", True) in actions
        assert ("login", False) in actions
        assert all("Passw0rd123" not in str(l.detail) and "Bad12345x" not in str(l.detail) for l in logs)


def test_user_isolation_on_knowledge_bases(client, make_user):
    a = make_user("alice2")
    b = make_user("bob2")
    kb = client.post("/api/knowledge-bases", headers=a, json={"name": "A 的资料", "description": "private"})
    assert kb.status_code == 201
    kb_id = kb.json()["id"]

    assert client.get(f"/api/knowledge-bases/{kb_id}", headers=a).status_code == 200
    # B 直接按 id 访问 → 404（不泄露存在性）
    assert client.get(f"/api/knowledge-bases/{kb_id}", headers=b).status_code == 404
    assert client.get("/api/knowledge-bases", headers=b).json() == []
    assert len(client.get("/api/knowledge-bases", headers=a).json()) == 1
    # 同一用户重名 → 409；不同用户可重名
    assert client.post("/api/knowledge-bases", headers=a, json={"name": "A 的资料"}).status_code == 409
    assert client.post("/api/knowledge-bases", headers=b, json={"name": "A 的资料"}).status_code == 201
    assert client.get(f"/api/knowledge-bases/{uuid.uuid4()}", headers=a).status_code == 404


def test_admin_cannot_read_other_users_private_kb(client, make_user, make_admin):
    a = make_user("alice3")
    admin = make_admin()
    kb_id = client.post("/api/knowledge-bases", headers=a, json={"name": "secret"}).json()["id"]
    assert client.get(f"/api/knowledge-bases/{kb_id}", headers=admin).status_code == 404
