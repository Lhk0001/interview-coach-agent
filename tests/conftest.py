"""pytest 公共配置：独立 MySQL 测试库、强制 Mock 模式。

默认连接 docker compose 启动的 MySQL（127.0.0.1:3307）上的测试库 interview_coach_test；
可通过环境变量 TEST_DATABASE_URL 覆盖（CI 中使用 root 账号自动创建测试库）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_TEST_DATABASE_URL = (
    "mysql+pymysql://interview:interview@127.0.0.1:3307/interview_coach_test?charset=utf8mb4"
)


def _clean_tables() -> None:
    """清空所有业务表（子表在前），比每用例 drop_all/create_all 快很多。"""
    from sqlalchemy import delete

    from backend import db
    from backend.models import (
        AuthTokenModel,
        EvaluationModel,
        MessageModel,
        ReportModel,
        SessionModel,
        UserModel,
    )

    with db.session_scope() as session:
        for model in (
            ReportModel,
            EvaluationModel,
            MessageModel,
            SessionModel,
            AuthTokenModel,
            UserModel,
        ):
            session.execute(delete(model))


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """每个用例：切到测试库 → 确保表结构 → 清空业务表 → Mock 模式 → 关闭文件日志与配置持久化。"""
    monkeypatch.setenv("DATABASE_URL", os.getenv("TEST_DATABASE_URL") or DEFAULT_TEST_DATABASE_URL)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("LOG_FORMAT", "text")
    monkeypatch.setenv("LOG_FILE", "")
    monkeypatch.setenv("LLM_CONFIG_DIR", "")
    # 简历源文件写到临时目录，避免污染仓库 data/
    monkeypatch.setenv("RESUME_DIR", str(tmp_path / "resumes"))
    # 测试不启用登录 / 注册限流（专用用例会单独打开）
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "0")
    # 默认关闭 MCP 工具调用，避免无关用例拉起子进程；MCP 相关用例会单独打开
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "0")

    from backend import config, db, mcp_client, skills, tools

    config.reset_runtime_llm_cache()
    skills.reset_cache()
    tools.reset_cache()
    db.reset_engine()
    db.ensure_database()
    db.init_db(drop_all=False)
    _clean_tables()
    yield
    config.reset_runtime_llm_cache()
    tools.reset_cache()
    mcp_client.shutdown()
    skills.reset_cache()
    db.reset_engine()


_DEFAULT_PASSWORD_HASH: str | None = None


@pytest.fixture()
def default_user():
    """测试用默认账号（直接写库，避免每个接口测试都注册；密码哈希复用）。"""
    global _DEFAULT_PASSWORD_HASH
    from backend import security, store

    username = "tester"
    password = "test-pass-123"
    if _DEFAULT_PASSWORD_HASH is None:
        _DEFAULT_PASSWORD_HASH = security.hash_password(password)
    user = store.create_user(username, _DEFAULT_PASSWORD_HASH)
    return {"user": user, "username": username, "password": password}


@pytest.fixture()
def auth_client(default_user, monkeypatch):
    """已登录的 TestClient（使用 Cookie 会话）。"""
    from fastapi.testclient import TestClient

    from backend import main

    monkeypatch.setattr(main, "_agent", None)
    with TestClient(main.app) as client:
        res = client.post(
            "/api/auth/login",
            json={"username": default_user["username"], "password": default_user["password"]},
        )
        assert res.status_code == 200, res.text
        yield client
