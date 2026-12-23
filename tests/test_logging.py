from __future__ import annotations

import json
import logging
import sys

import pytest

from backend import config, security, store
from backend.agent import InterviewAgent
from backend.llm import LLMClient, LLMError, parse_json
from backend.logging_config import (
    REQUEST_ID_HEADER,
    JsonFormatter,
    RequestIdFilter,
    TextFormatter,
    get_request_id,
    normalize_request_id,
    reset_request_id,
    set_request_id,
    setup_logging,
)

LONG_ANSWER = (
    "在项目中，我负责检索链路优化：首先用 BGE-M3 替换原有向量模型，使召回率从 72% 提升到 89%；"
    "其次引入重排序模型，Top5 命中率提升 12%；最后通过问题改写降低无答案比例，"
    "最终首答准确率提升了 15%，响应耗时控制在 1.2 秒内。"
)


def _record(level: int = logging.INFO, message: str = "hello", **extra) -> logging.LogRecord:
    record = logging.LogRecord("backend.test", level, __file__, 1, message, (), None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


@pytest.fixture()
def client(auth_client):
    return auth_client


# ------------------------------ 格式化 ------------------------------


def test_json_formatter_serializes_structured_fields():
    record = _record(
        message="回答已处理",
        request_id="req-1",
        session_id="s1",
        question_index=1,
        duration_ms=12.5,
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["level"] == "INFO"
    assert payload["logger"] == "backend.test"
    assert payload["request_id"] == "req-1"
    assert payload["message"] == "回答已处理"
    assert payload["session_id"] == "s1"
    assert payload["question_index"] == 1
    assert payload["duration_ms"] == 12.5
    assert payload["time"]


def test_json_formatter_includes_exception():
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord(
            "backend.test", logging.ERROR, __file__, 1, "失败", (), sys.exc_info()
        )
    payload = json.loads(JsonFormatter().format(record))
    assert "RuntimeError: boom" in payload["exception"]


def test_text_formatter_contains_request_id_and_extras():
    record = _record(message="请求完成", request_id="req-2", status=200, duration_ms=3.2)
    line = TextFormatter().format(record)
    assert "[req-2]" in line
    assert "请求完成" in line
    assert "status=200" in line
    assert "duration_ms=3.2" in line


# ------------------------------ 请求追踪 ------------------------------


def test_request_id_context_and_filter():
    token = set_request_id("ctx-1")
    try:
        record = logging.LogRecord("backend.test", logging.INFO, __file__, 1, "x", (), None)
        assert RequestIdFilter().filter(record) is True
        assert record.request_id == "ctx-1"
        assert get_request_id() == "ctx-1"
    finally:
        reset_request_id(token)
    assert get_request_id() == "-"


def test_normalize_request_id():
    assert normalize_request_id("abc-123_XYZ.1") == "abc-123_XYZ.1"
    assert len(normalize_request_id(None)) == 16
    assert normalize_request_id("bad id!") != "bad id!"
    assert len(normalize_request_id("bad id!")) == 16


# ------------------------------ 配置与初始化 ------------------------------


def test_log_config_env(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.setenv("LOG_FILE", "")
    monkeypatch.setenv("LOG_MAX_BYTES", "2048")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "2")
    assert config.log_level() == "DEBUG"
    assert config.log_format() == "json"
    assert config.log_file() == ""
    assert config.log_max_bytes() == 2048
    assert config.log_backup_count() == 2


def test_log_config_invalid_falls_back(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "TRACE")
    monkeypatch.setenv("LOG_FORMAT", "yaml")
    monkeypatch.setenv("LOG_MAX_BYTES", "1")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "abc")
    assert config.log_level() == config.DEFAULT_LOG_LEVEL
    assert config.log_format() == config.DEFAULT_LOG_FORMAT
    assert config.log_max_bytes() == config.DEFAULT_LOG_MAX_BYTES
    assert config.log_backup_count() == config.DEFAULT_LOG_BACKUP_COUNT


def test_setup_logging_is_idempotent(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("LOG_FORMAT", "text")
    monkeypatch.setenv("LOG_FILE", "")
    setup_logging(force=True)
    root = logging.getLogger()
    app_handlers = [h for h in root.handlers if getattr(h, "_app_handler", False)]
    assert len(app_handlers) == 1
    assert root.level == logging.INFO
    setup_logging()
    assert len([h for h in root.handlers if getattr(h, "_app_handler", False)]) == 1
    assert logging.getLogger("uvicorn.access").disabled is True
    for name in ("httpx", "httpx2", "httpcore", "httpcore2", "openai"):
        assert logging.getLogger(name).level == logging.WARNING


def test_file_logging_writes_json(tmp_path, monkeypatch):
    log_file = tmp_path / "logs" / "app.log"
    monkeypatch.setenv("LOG_FILE", str(log_file))
    monkeypatch.setenv("LOG_FORMAT", "json")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    setup_logging(force=True)
    try:
        logging.getLogger("backend.test").info("file-log-check", extra={"session_id": "s-file"})
        for handler in logging.getLogger().handlers:
            handler.flush()
        content = log_file.read_text(encoding="utf-8")
        lines = [line for line in content.splitlines() if "file-log-check" in line]
        assert lines, content
        payload = json.loads(lines[-1])
        assert payload["session_id"] == "s-file"
    finally:
        monkeypatch.setenv("LOG_FILE", "")
        monkeypatch.setenv("LOG_FORMAT", "text")
        monkeypatch.setenv("LOG_LEVEL", "INFO")
        setup_logging(force=True)


# ------------------------------ LLM 日志 ------------------------------


def _fake_openai(monkeypatch, *, response=None, error: Exception | None = None):
    class _Completions:
        def create(self, **kwargs):
            if error is not None:
                raise error
            return response

    class _Chat:
        completions = _Completions()

    class _OpenAI:
        def __init__(self, **kwargs):
            self.chat = _Chat()

    monkeypatch.setattr("openai.OpenAI", _OpenAI)


def test_llm_logs_metrics_without_prompt_content(caplog, monkeypatch):
    class _Message:
        content = '{"ok": true}'

    class _Choice:
        message = _Message()
        finish_reason = "stop"

    class _Usage:
        prompt_tokens = 12
        completion_tokens = 8

    class _Response:
        choices = [_Choice()]
        usage = _Usage()

    _fake_openai(monkeypatch, response=_Response())
    client = LLMClient(api_key="sk-test-secret", model="fake-model")
    with caplog.at_level(logging.INFO):
        content = client.chat([{"role": "user", "content": "secret prompt body"}])
    assert content == '{"ok": true}'

    records = [r for r in caplog.records if r.name == "backend.llm" and r.message == "大模型调用完成"]
    assert records
    record = records[-1]
    assert record.model == "fake-model"
    assert record.prompt_chars == len("secret prompt body")
    assert record.response_chars == len('{"ok": true}')
    assert record.prompt_tokens == 12
    assert record.completion_tokens == 8
    assert record.latency_ms >= 0
    assert "secret prompt body" not in caplog.text
    assert "sk-test-secret" not in caplog.text


def test_llm_logs_failure_without_secrets(caplog, monkeypatch):
    _fake_openai(monkeypatch, error=RuntimeError("upstream down"))
    client = LLMClient(api_key="sk-test-secret", model="fake-model")
    with caplog.at_level(logging.ERROR):
        with pytest.raises(LLMError):
            client.chat([{"role": "user", "content": "hi"}])
    records = [r for r in caplog.records if r.name == "backend.llm" and r.message == "大模型调用失败"]
    assert records
    assert "upstream down" in records[-1].error
    assert "sk-test-secret" not in caplog.text


def test_llm_mock_and_invalid_json_are_logged(caplog):
    with caplog.at_level(logging.WARNING):
        with pytest.raises(LLMError):
            LLMClient().chat([{"role": "user", "content": "hi"}])
        with pytest.raises(LLMError):
            parse_json("not json")
    messages = [r.message for r in caplog.records]
    assert "Mock 模式下调用了大模型接口" in messages
    assert "模型返回内容不是合法 JSON" in messages


# ------------------------------ 接口与链路 ------------------------------


def test_api_returns_request_id_and_access_log(client, caplog):
    with caplog.at_level(logging.INFO):
        res = client.get("/api/presets", headers={REQUEST_ID_HEADER: "req-abc-1"})
    assert res.status_code == 200
    assert res.headers[REQUEST_ID_HEADER] == "req-abc-1"
    records = [
        r
        for r in caplog.records
        if r.name == "backend.main" and getattr(r, "path", "") == "/api/presets"
    ]
    assert records
    access = records[-1]
    assert access.request_id == "req-abc-1"
    assert access.status == 200
    assert access.method == "GET"
    assert isinstance(access.duration_ms, float)


def test_api_generates_request_id_when_missing_or_invalid(client):
    res = client.get("/api/health", headers={REQUEST_ID_HEADER: "bad id!"})
    assert res.status_code == 200
    request_id = res.headers[REQUEST_ID_HEADER]
    assert request_id != "bad id!"
    assert len(request_id) == 16


def test_agent_logs_carry_request_id_from_request(client, caplog):
    with caplog.at_level(logging.INFO):
        res = client.post(
            "/api/sessions",
            json={"job_role": "产品经理", "max_questions": 3},
            headers={REQUEST_ID_HEADER: "req-flow-1"},
        )
    assert res.status_code == 201
    agent_records = [r for r in caplog.records if r.name == "backend.agent"]
    assert agent_records
    assert {r.message for r in agent_records} >= {"创建面试会话", "会话已开始"}
    assert all(r.request_id == "req-flow-1" for r in agent_records)
    assert any(getattr(r, "session_id", "") for r in agent_records)


def test_business_error_logged_with_operation_and_status(client, caplog):
    with caplog.at_level(logging.INFO):
        res = client.post("/api/sessions/not-exist/answer", json={"content": "x"})
    assert res.status_code == 404
    records = [
        r
        for r in caplog.records
        if r.name == "backend.main" and getattr(r, "operation", None) == "answer"
    ]
    assert records
    record = records[-1]
    assert record.status == 404
    assert record.session_id == "not-exist"


def test_unhandled_exception_returns_500_json_and_logs_stack(client, monkeypatch, caplog):
    def _boom(*args, **kwargs):
        raise RuntimeError("db exploded")

    monkeypatch.setattr(config, "llm_public_settings", _boom)
    with caplog.at_level(logging.ERROR):
        res = client.get("/api/health")
    assert res.status_code == 500
    assert res.json() == {"detail": "服务器内部错误，请稍后重试"}
    assert res.headers[REQUEST_ID_HEADER]
    assert "db exploded" in caplog.text


# ------------------------------ 业务日志 ------------------------------


class _FailingLLM:
    mock = False
    model = "failing-model"

    def chat_json(self, *args, **kwargs):
        raise LLMError("model unavailable")


def test_report_fallback_is_logged(monkeypatch, caplog):
    user_id = store.create_user("log_user", security.hash_password("pass-123456"))["id"]
    agent = InterviewAgent()
    sid = agent.create_session(
        {
            "job_role": "AI应用开发工程师",
            "level": "中级",
            "interview_type": "综合面",
            "difficulty": "中等",
            "max_questions": 3,
        },
        user_id,
    )["session"]["id"]
    agent.answer(sid, LONG_ANSWER, user_id)
    agent.llm = _FailingLLM()

    with caplog.at_level(logging.WARNING):
        res = agent.finish(sid, user_id)
    assert "本地规则兜底" in res["detail"]["report"]["summary"]
    records = [
        r for r in caplog.records if r.name == "backend.agent" and "本地规则兜底" in r.message
    ]
    assert records
    assert records[-1].session_id == sid
    assert records[-1].user_id == user_id
    assert records[-1].levelno == logging.WARNING
