from __future__ import annotations

import pytest

from backend import config
from backend.llm import LLMClient, LLMError, build_llm, parse_json


def test_parse_json_plain():
    assert parse_json('{"a": 1}') == {"a": 1}


def test_parse_json_with_code_fence():
    assert parse_json('```json\n{"question": "Q"}\n```') == {"question": "Q"}


def test_parse_json_with_surrounding_text():
    assert parse_json('结果如下：{"score": 80} 以上') == {"score": 80}


def test_parse_json_invalid_raises():
    with pytest.raises(LLMError):
        parse_json("not json")
    with pytest.raises(LLMError):
        parse_json('["a", "list"]')


def test_build_llm_defaults_to_mock_without_key():
    client = build_llm()
    assert client.mock is True
    assert client.model == config.MOCK_MODEL


def test_build_llm_uses_real_settings_when_key_present(monkeypatch):
    monkeypatch.setenv("LLM_MODE", "auto")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-key")
    monkeypatch.setenv("LLM_MODEL", "deepseek-chat")
    client = build_llm()
    assert client.mock is False
    assert client.model == "deepseek-chat"
    assert client.api_key == "sk-test-key"


def test_mock_client_chat_raises():
    with pytest.raises(LLMError):
        LLMClient().chat([{"role": "user", "content": "hi"}])


def test_database_url_uses_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://u:p@localhost:3306/custom?charset=utf8mb4")
    assert config.database_url() == "mysql+pymysql://u:p@localhost:3306/custom?charset=utf8mb4"


def test_default_database_url_is_mysql():
    assert config.DEFAULT_DATABASE_URL.startswith("mysql+pymysql://")
    assert "charset=utf8mb4" in config.DEFAULT_DATABASE_URL
