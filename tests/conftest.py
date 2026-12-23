"""pytest 公共配置：隔离数据目录、强制 Mock 模式。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """每个用例独立的 SQLite 数据目录 + 强制 Mock 模式，避免污染本地 data/。"""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    return tmp_path / "data"
