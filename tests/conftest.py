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


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    """每个用例：切到测试库 → 尝试建库 → 删表重建 → Mock 模式 → 关闭文件日志。"""
    monkeypatch.setenv("DATABASE_URL", os.getenv("TEST_DATABASE_URL") or DEFAULT_TEST_DATABASE_URL)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("LOG_FORMAT", "text")
    monkeypatch.setenv("LOG_FILE", "")

    from backend import db

    db.reset_engine()
    db.ensure_database()
    db.init_db(drop_all=True)
    yield
    db.reset_engine()
