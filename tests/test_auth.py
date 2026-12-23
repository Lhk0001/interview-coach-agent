from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend import auth, main, security, store


@pytest.fixture()
def app_client(monkeypatch):
    monkeypatch.setattr(main, "_agent", None)
    with TestClient(main.app) as client:
        yield client


def _register(client: TestClient, username: str = "alice", password: str = "alice-pass-123"):
    return client.post("/api/auth/register", json={"username": username, "password": password})


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_unauthenticated_requests_are_rejected(app_client):
    assert app_client.get("/api/health").status_code == 200
    assert app_client.get("/api/presets").status_code == 401
    assert app_client.get("/api/sessions").status_code == 401
    assert app_client.post("/api/sessions", json={}).status_code == 401
    assert app_client.get("/api/llm/config").status_code == 401
    assert app_client.post("/api/llm/config", json={"api_key": "sk-1234567890"}).status_code == 401
    assert app_client.get("/api/auth/me").status_code == 401
    assert app_client.get("/api/sessions").json()["detail"] == "请先登录"


def test_register_login_logout_flow(app_client):
    res = _register(app_client)
    assert res.status_code == 201
    user = res.json()["user"]
    assert user["username"] == "alice"
    assert "password_hash" not in user
    set_cookie = res.headers.get("set-cookie", "")
    assert auth.SESSION_COOKIE_NAME in set_cookie
    assert "httponly" in set_cookie.lower()

    me = app_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["id"] == user["id"]

    token = app_client.cookies.get(auth.SESSION_COOKIE_NAME)
    assert token

    assert app_client.post("/api/auth/logout").status_code == 200
    assert app_client.get("/api/auth/me").status_code == 401

    # 登出后旧令牌已撤销（Bearer 同样失效）
    app_client.cookies.clear()
    assert (
        app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )

    bad = _login(app_client, "alice", "wrong-pass-123")
    assert bad.status_code == 401
    assert bad.json()["detail"] == "用户名或密码错误"

    ok = _login(app_client, "alice", "alice-pass-123")
    assert ok.status_code == 200
    assert ok.json()["user"]["username"] == "alice"
    assert app_client.get("/api/auth/me").status_code == 200


def test_register_validation_and_duplicate(app_client):
    assert _register(app_client, username="a").status_code == 400
    assert _register(app_client, username="alice", password="123").status_code == 400
    assert _register(app_client, username="bad user", password="valid-pass").status_code == 400
    assert _register(app_client, username="bob", password="bob-pass-123").status_code == 201

    app_client.post("/api/auth/logout")
    dup = _register(app_client, username="bob", password="bob-pass-123")
    assert dup.status_code == 400
    assert "已存在" in dup.json()["detail"]


def test_change_password_flow(app_client):
    assert _register(app_client, username="dave", password="dave-pass-123").status_code == 201

    # 旧密码错误
    bad = app_client.post(
        "/api/auth/change-password",
        json={"old_password": "wrong-pass", "new_password": "new-pass-456"},
    )
    assert bad.status_code == 400
    assert "旧密码" in bad.json()["detail"]

    # 新密码过短
    short = app_client.post(
        "/api/auth/change-password",
        json={"old_password": "dave-pass-123", "new_password": "123"},
    )
    assert short.status_code == 400

    # 新密码与旧密码相同
    same = app_client.post(
        "/api/auth/change-password",
        json={"old_password": "dave-pass-123", "new_password": "dave-pass-123"},
    )
    assert same.status_code == 400

    # 正常修改
    ok = app_client.post(
        "/api/auth/change-password",
        json={"old_password": "dave-pass-123", "new_password": "new-pass-456"},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    # 改密后当前会话仍有效（保留当前令牌）
    assert app_client.get("/api/auth/me").status_code == 200

    app_client.post("/api/auth/logout")

    # 旧密码登录失败，新密码登录成功
    assert _login(app_client, "dave", "dave-pass-123").status_code == 401
    assert _login(app_client, "dave", "new-pass-456").status_code == 200


def test_delete_account_cleans_up_data(app_client):
    # 未登录注销返回 401
    assert app_client.delete("/api/auth/account").status_code == 401

    assert _register(app_client, username="eve", password="eve-pass-123").status_code == 201
    created = app_client.post("/api/sessions", json={"job_role": "前端工程师", "max_questions": 3})
    assert created.status_code == 201
    sid = created.json()["session"]["id"]

    res = app_client.delete("/api/auth/account")
    assert res.status_code == 200
    assert res.json()["ok"] is True

    # 注销后登录态失效
    assert app_client.get("/api/auth/me").status_code == 401

    # 原用户名可重新注册，且历史会话已彻底清理
    assert _register(app_client, username="eve", password="eve-pass-123").status_code == 201
    assert app_client.get("/api/sessions").json()["sessions"] == []
    assert app_client.get(f"/api/sessions/{sid}").status_code == 404


def test_password_hashing_uses_scrypt_with_salt():
    stored1 = security.hash_password("secret-123")
    stored2 = security.hash_password("secret-123")
    assert stored1.startswith("scrypt$")
    assert stored1 != stored2
    assert "secret-123" not in stored1
    assert security.verify_password("secret-123", stored1)
    assert not security.verify_password("wrong-pass", stored1)
    assert not security.verify_password("secret-123", "broken-hash")


def test_bearer_token_supported_and_expired_token_rejected(app_client):
    assert _register(app_client, username="carol").status_code == 201
    token = app_client.cookies.get(auth.SESSION_COOKIE_NAME)
    assert token

    app_client.cookies.clear()
    me = app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200

    expired = security.generate_token()
    store.create_auth_token(
        me.json()["user"]["id"],
        security.hash_token(expired),
        store.now() - timedelta(seconds=1),
    )
    expired_res = app_client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert expired_res.status_code == 401


def test_sessions_are_isolated_between_users(app_client):
    assert _register(app_client, username="alice").status_code == 201
    created = app_client.post(
        "/api/sessions", json={"job_role": "产品经理", "max_questions": 3}
    )
    assert created.status_code == 201
    sid = created.json()["session"]["id"]

    with TestClient(main.app) as bob:
        assert _register(bob, username="bob").status_code == 201
        assert bob.get("/api/sessions").json()["sessions"] == []
        assert bob.get(f"/api/sessions/{sid}").status_code == 404
        assert bob.delete(f"/api/sessions/{sid}").status_code == 404
        assert (
            bob.post(f"/api/sessions/{sid}/answer", json={"content": "回答内容"}).status_code == 404
        )
        assert bob.post(f"/api/sessions/{sid}/hint").status_code == 404
        assert bob.post(f"/api/sessions/{sid}/skip").status_code == 404
        assert bob.post(f"/api/sessions/{sid}/finish").status_code == 404

    listed = app_client.get("/api/sessions").json()["sessions"]
    assert [item["id"] for item in listed] == [sid]
    assert app_client.get(f"/api/sessions/{sid}").status_code == 200
    answer = app_client.post(
        f"/api/sessions/{sid}/answer",
        json={
            "content": (
                "在项目中我负责检索链路优化：首先替换向量模型，召回率从 72% 提升到 89%；"
                "其次引入重排序模型，Top5 命中率提升 12%，响应耗时控制在 1.2 秒内。"
            )
        },
    )
    assert answer.status_code == 200
