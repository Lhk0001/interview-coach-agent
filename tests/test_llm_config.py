from __future__ import annotations

import json
import logging

import pytest

from backend import config, main
from backend.llm import build_llm
from backend.logging_config import REQUEST_ID_HEADER

CUSTOM_KEY = "sk-custom-test-1234567890"
OTHER_KEY = "sk-other-user-9876543210"


@pytest.fixture()
def client(auth_client):
    return auth_client


# ------------------------------ 配置解析与隔离 ------------------------------


def test_runtime_override_takes_precedence_and_clears(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    user_id = "unit-user-a"
    assert config.llm_settings(user_id)["mock"] is True
    assert config.llm_source(user_id) == "mock"

    public = config.set_runtime_llm_config(
        user_id,
        api_key=CUSTOM_KEY,
        base_url="https://example.com/v1",
        model="custom-model",
    )
    assert public["mode"] == "api"
    assert public["source"] == "runtime"
    assert public["model"] == "custom-model"
    assert public["base_url"] == "https://example.com/v1"
    assert public["api_key_masked"] == "sk-****7890"
    assert public["persisted"] is False  # conftest 中 LLM_CONFIG_DIR="" 关闭持久化
    assert CUSTOM_KEY not in json.dumps(public, ensure_ascii=False)

    settings = config.llm_settings(user_id)
    assert settings["mock"] is False
    assert settings["api_key"] == CUSTOM_KEY
    assert settings["source"] == "runtime"
    llm = build_llm(user_id)
    assert llm.mock is False
    assert llm.model == "custom-model"
    assert llm.base_url == "https://example.com/v1"

    config.clear_runtime_llm_config(user_id)
    assert config.llm_settings(user_id)["mock"] is True
    assert config.llm_source(user_id) == "mock"


def test_update_without_key_keeps_existing_runtime_key():
    user_id = "unit-user-update"
    config.set_runtime_llm_config(
        user_id, api_key=CUSTOM_KEY, base_url="https://a.example/v1", model="m1"
    )
    public = config.set_runtime_llm_config(
        user_id, api_key="", base_url="https://b.example/v1", model="m2"
    )
    assert public["model"] == "m2"
    assert public["base_url"] == "https://b.example/v1"
    assert config.llm_settings(user_id)["api_key"] == CUSTOM_KEY


def test_set_runtime_requires_key_initially():
    with pytest.raises(ValueError):
        config.set_runtime_llm_config("unit-user-empty", api_key="", base_url="", model="")


def test_runtime_config_is_isolated_per_user():
    config.set_runtime_llm_config("unit-user-1", api_key=CUSTOM_KEY, model="model-1")
    assert config.llm_source("unit-user-1") == "runtime"
    assert config.llm_source("unit-user-2") == "mock"
    assert config.llm_settings("unit-user-2")["mock"] is True
    assert config.llm_settings("unit-user-1")["model"] == "model-1"


def test_mask_and_placeholder_helpers():
    assert config.mask_api_key("") == ""
    assert config.mask_api_key("short") == "****"
    assert config.mask_api_key("sk-1234567890") == "sk-****7890"
    assert config.is_placeholder_key("")
    assert config.is_placeholder_key("sk-xxx-demo")
    assert config.is_placeholder_key("your-key")
    assert not config.is_placeholder_key(CUSTOM_KEY)


def test_env_key_is_masked_and_not_exposed(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "auto")
    monkeypatch.setenv("LLM_API_KEY", CUSTOM_KEY)
    public = config.llm_public_settings()
    assert public["mode"] == "api"
    assert public["source"] == "env"
    assert public["api_key_masked"] == "sk-****7890"
    assert CUSTOM_KEY not in json.dumps(public, ensure_ascii=False)


# ------------------------------ 持久化 ------------------------------


def test_runtime_config_persists_and_reloads_per_user(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_CONFIG_DIR", str(tmp_path))
    user_id = "persist_user_a"
    public = config.set_runtime_llm_config(
        user_id, api_key=CUSTOM_KEY, base_url="https://example.com/v1", model="custom-model"
    )
    assert public["persisted"] is True
    config_file = tmp_path / f"{user_id}.json"
    assert config_file.is_file()
    saved = json.loads(config_file.read_text(encoding="utf-8"))
    assert saved == {
        "api_key": CUSTOM_KEY,
        "base_url": "https://example.com/v1",
        "model": "custom-model",
    }

    # 模拟进程重启：清空内存缓存后从文件恢复
    config.reset_runtime_llm_cache()
    assert config.load_runtime_llm_config(user_id) is True
    settings = config.llm_settings(user_id)
    assert settings["mock"] is False
    assert settings["source"] == "runtime"
    assert settings["api_key"] == CUSTOM_KEY
    assert settings["model"] == "custom-model"
    assert config.llm_public_settings(user_id)["persisted"] is True

    # 再次清空缓存后，读取配置也会自动从文件懒加载
    config.reset_runtime_llm_cache()
    assert config.llm_source(user_id) == "runtime"

    config.clear_runtime_llm_config(user_id)
    assert not config_file.exists()
    assert config.llm_settings(user_id)["mock"] is True


def test_corrupted_config_file_is_ignored_without_leaking(tmp_path, monkeypatch, caplog):
    config_file = tmp_path / "bad_user.json"
    config_file.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setenv("LLM_CONFIG_DIR", str(tmp_path))
    config.reset_runtime_llm_cache()
    with caplog.at_level(logging.WARNING):
        assert config.load_runtime_llm_config("bad_user") is False
    assert config.llm_settings("bad_user")["mock"] is True
    assert "not valid json" not in caplog.text
    assert config_file.exists()  # 损坏文件保留，不主动删除


def test_persistence_disabled_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_CONFIG_DIR", "")
    public = config.set_runtime_llm_config("mem_user", api_key=CUSTOM_KEY, model="only-memory")
    assert public["persisted"] is False
    assert not (tmp_path / "mem_user.json").exists()


def test_runtime_config_cache_refreshes_when_file_changes_externally(tmp_path, monkeypatch):
    """多 worker 共享配置目录：另一进程改写文件后，本进程缓存应按文件指纹失效重读。"""
    monkeypatch.setenv("LLM_CONFIG_DIR", str(tmp_path))
    config.reset_runtime_llm_cache()
    user_id = "multi_worker_user"
    config.set_runtime_llm_config(user_id, api_key=CUSTOM_KEY, model="first-model")
    assert config.llm_settings(user_id)["model"] == "first-model"

    # 模拟另一个 worker 写入新配置（文件 mtime / size 变化）
    config._persist_user_llm(
        user_id,
        {"api_key": OTHER_KEY, "base_url": "https://other.example/v1", "model": "second-model"},
    )
    settings = config.llm_settings(user_id)
    assert settings["model"] == "second-model"
    assert settings["api_key"] == OTHER_KEY


# ------------------------------ 接口（需登录） ------------------------------


def test_llm_config_api_apply_health_and_clear(client, default_user, caplog):
    initial = client.get("/api/llm/config")
    assert initial.status_code == 200
    assert initial.json()["mode"] == "mock"
    assert initial.json()["source"] == "mock"
    assert "api_key" not in initial.json()
    assert client.get("/api/health").json()["mode"] == "mock"

    with caplog.at_level(logging.INFO):
        res = client.post(
            "/api/llm/config",
            json={
                "api_key": CUSTOM_KEY,
                "base_url": "https://example.com/v1",
                "model": "custom-model",
            },
            headers={REQUEST_ID_HEADER: "req-llm-1"},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "api"
    assert body["model"] == "custom-model"
    assert body["source"] == "runtime"
    assert body["api_key_masked"] == "sk-****7890"
    assert CUSTOM_KEY not in res.text

    health = client.get("/api/health").json()
    assert health["mode"] == "api"
    assert health["source"] == "runtime"
    assert health["model"] == "custom-model"

    user_id = default_user["user"]["id"]
    scoped_agent = main.get_request_agent(user_id)
    assert scoped_agent.llm.mock is False
    assert scoped_agent.llm.model == "custom-model"

    records = [
        r
        for r in caplog.records
        if r.name == "backend.main" and r.message == "已应用自定义模型配置"
    ]
    assert records
    assert records[-1].api_key_masked == "sk-****7890"
    assert records[-1].model == "custom-model"
    assert records[-1].user_id == user_id
    assert records[-1].request_id == "req-llm-1"
    assert CUSTOM_KEY not in caplog.text

    cleared = client.delete("/api/llm/config")
    assert cleared.status_code == 200
    assert cleared.json()["mode"] == "mock"
    assert cleared.json()["source"] == "mock"
    assert client.get("/api/health").json()["mode"] == "mock"


def test_llm_config_api_update_without_retyping_key(client):
    first = client.post(
        "/api/llm/config",
        json={"api_key": CUSTOM_KEY, "base_url": "https://a.example/v1", "model": "m1"},
    )
    assert first.status_code == 200
    second = client.post(
        "/api/llm/config",
        json={"api_key": "", "base_url": "https://b.example/v1", "model": "m2"},
    )
    assert second.status_code == 200
    body = second.json()
    assert body["model"] == "m2"
    assert body["base_url"] == "https://b.example/v1"
    assert body["source"] == "runtime"
    assert CUSTOM_KEY not in second.text


def test_llm_config_api_validation(client):
    assert client.post("/api/llm/config", json={}).status_code == 400
    assert client.post("/api/llm/config", json={"api_key": "sk-xxxx"}).status_code == 400
    assert client.post("/api/llm/config", json={"api_key": "short"}).status_code == 400
    assert (
        client.post(
            "/api/llm/config", json={"api_key": CUSTOM_KEY, "base_url": "ftp://example.com"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/llm/config", json={"api_key": CUSTOM_KEY, "base_url": "not-a-url"}
        ).status_code
        == 400
    )


def test_llm_config_api_is_isolated_between_users(tmp_path, monkeypatch, default_user):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("LLM_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(main, "_agent", None)
    with TestClient(main.app) as alice, TestClient(main.app) as bob:
        assert (
            alice.post(
                "/api/auth/login",
                json={"username": default_user["username"], "password": default_user["password"]},
            ).status_code
            == 200
        )
        reg = bob.post(
            "/api/auth/register",
            json={"username": "bob_cfg", "password": "bob-pass-123"},
        )
        assert reg.status_code == 201
        assert bob.get("/api/health").json()["mode"] == "mock"

        saved = alice.post(
            "/api/llm/config",
            json={"api_key": CUSTOM_KEY, "base_url": "https://a.example/v1", "model": "alice-model"},
        )
        assert saved.status_code == 200
        assert saved.json()["persisted"] is True
        assert (tmp_path / f"{default_user['user']['id']}.json").is_file()

        assert alice.get("/api/health").json()["model"] == "alice-model"
        assert bob.get("/api/llm/config").json()["mode"] == "mock"
        assert bob.get("/api/health").json()["mode"] == "mock"

        bob.post(
            "/api/llm/config",
            json={"api_key": OTHER_KEY, "base_url": "https://b.example/v1", "model": "bob-model"},
        )
        assert alice.get("/api/health").json()["model"] == "alice-model"
        assert bob.get("/api/health").json()["model"] == "bob-model"
        assert bob.get("/api/llm/config").json()["api_key_masked"] == "sk-****3210"

        assert alice.delete("/api/llm/config").status_code == 200
        assert alice.get("/api/health").json()["mode"] == "mock"
        assert bob.get("/api/health").json()["model"] == "bob-model"


def test_llm_config_api_persists_to_file(tmp_path, monkeypatch, default_user):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("LLM_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(main, "_agent", None)
    user_id = default_user["user"]["id"]
    config_file = tmp_path / f"{user_id}.json"
    with TestClient(main.app) as client:
        assert (
            client.post(
                "/api/auth/login",
                json={"username": default_user["username"], "password": default_user["password"]},
            ).status_code
            == 200
        )
        res = client.post(
            "/api/llm/config",
            json={"api_key": CUSTOM_KEY, "base_url": "https://example.com/v1", "model": "m1"},
        )
        assert res.status_code == 200
        assert res.json()["persisted"] is True
        assert CUSTOM_KEY not in res.text
        assert config_file.is_file()
        assert json.loads(config_file.read_text(encoding="utf-8"))["api_key"] == CUSTOM_KEY

        # 模拟服务重启：清空内存缓存，再次读取应从文件恢复
        config.reset_runtime_llm_cache()
        info = client.get("/api/llm/config").json()
        assert info["mode"] == "api"
        assert info["source"] == "runtime"
        assert info["model"] == "m1"
        assert CUSTOM_KEY not in json.dumps(info, ensure_ascii=False)

        cleared = client.delete("/api/llm/config")
        assert cleared.status_code == 200
        assert cleared.json()["persisted"] is False
        assert not config_file.exists()


# ------------------------------ 请求级 Key（API 客户端） ------------------------------


def test_request_header_override_has_highest_priority():
    user_id = "unit-user-req"
    config.set_runtime_llm_config(
        user_id, api_key=CUSTOM_KEY, base_url="https://server.example/v1", model="server-model"
    )
    assert config.llm_source(user_id) == "runtime"

    token = config.set_request_llm_override(
        api_key=OTHER_KEY, base_url="https://user.example/v1", model="user-model"
    )
    try:
        settings = config.llm_settings(user_id)
        assert settings["source"] == "request"
        assert settings["mock"] is False
        assert settings["api_key"] == OTHER_KEY
        assert settings["model"] == "user-model"
        llm = build_llm(user_id)
        assert llm.api_key == OTHER_KEY
        assert llm.model == "user-model"

        public = config.llm_public_settings(user_id)
        assert public["source"] == "request"
        assert public["api_key_masked"] == "sk-****3210"
        assert public["persisted"] is False
        assert OTHER_KEY not in json.dumps(public, ensure_ascii=False)
    finally:
        config.reset_request_llm_override(token)
    assert config.llm_source(user_id) == "runtime"
    assert config.llm_settings(user_id)["api_key"] == CUSTOM_KEY


def test_request_header_override_ignores_invalid_values():
    token = config.set_request_llm_override(api_key="short", base_url="not-a-url", model="x")
    try:
        assert config.has_request_llm_override() is False
        assert config.llm_settings()["source"] == "mock"
    finally:
        config.reset_request_llm_override(token)

    token = config.set_request_llm_override(api_key=OTHER_KEY, base_url="ftp://bad")
    try:
        settings = config.llm_settings()
        assert settings["source"] == "request"
        assert settings["base_url"] == config.DEFAULT_BASE_URL
        assert settings["model"] == config.DEFAULT_MODEL
    finally:
        config.reset_request_llm_override(token)


def test_request_scoped_agent_uses_header_llm(monkeypatch):
    monkeypatch.setattr(main, "_agent", None)
    base_agent = main.get_agent()
    assert base_agent.llm.mock is True

    token = config.set_request_llm_override(
        api_key=OTHER_KEY, base_url="https://user.example/v1", model="user-model"
    )
    try:
        scoped = main.get_request_agent()
        assert scoped is not base_agent
        assert scoped.llm.mock is False
        assert scoped.llm.api_key == OTHER_KEY
        assert scoped.llm.model == "user-model"
        assert base_agent.llm.mock is True
        assert main.get_request_agent() is not scoped
    finally:
        config.reset_request_llm_override(token)
    assert main.get_request_agent() is base_agent


def test_global_agent_never_uses_request_key_during_lazy_init(monkeypatch):
    """首个请求带用户 Key 时初始化全局 Agent，全局单例仍保持服务端默认（Mock）。"""
    monkeypatch.setattr(main, "_agent", None)
    token = config.set_request_llm_override(
        api_key=OTHER_KEY, base_url="https://user.example/v1", model="user-model"
    )
    try:
        global_agent = main.get_agent()
        assert global_agent.llm.mock is True
        assert global_agent.llm.api_key == ""
        scoped = main.get_request_agent()
        assert scoped is not global_agent
        assert scoped.llm.api_key == OTHER_KEY
    finally:
        config.reset_request_llm_override(token)


def test_per_request_key_isolation_via_headers(client, caplog):
    headers = {
        config.LLM_API_KEY_HEADER: OTHER_KEY,
        config.LLM_BASE_URL_HEADER: "https://user.example/v1",
        config.LLM_MODEL_HEADER: "user-model",
        REQUEST_ID_HEADER: "req-user-1",
    }
    with caplog.at_level(logging.INFO):
        health_user = client.get("/api/health", headers=headers).json()
        health_default = client.get("/api/health").json()

    assert health_user["mode"] == "api"
    assert health_user["source"] == "request"
    assert health_user["model"] == "user-model"
    assert health_default["mode"] == "mock"
    assert health_default["source"] == "mock"

    info_user = client.get("/api/llm/config", headers=headers).json()
    info_default = client.get("/api/llm/config").json()
    assert info_user["source"] == "request"
    assert info_user["api_key_masked"] == "sk-****3210"
    assert info_user["model"] == "user-model"
    assert info_default["source"] == "mock"

    assert OTHER_KEY not in caplog.text
    for record in caplog.records:
        assert OTHER_KEY not in str(record.__dict__)
