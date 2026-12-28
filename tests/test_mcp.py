from __future__ import annotations

import json

import pytest

from backend import mcp_client, mcp_server, security, store, tools
from backend.agent import InterviewAgent


@pytest.fixture()
def mcp_env(monkeypatch):
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "1")
    monkeypatch.setenv("AGENT_TOOL_MAX_ROUNDS", "2")
    monkeypatch.setenv("MCP_TIMEOUT_SECONDS", "20")
    tools.reset_cache()
    mcp_client.shutdown()
    yield
    mcp_client.shutdown()
    tools.reset_cache()


class _FakeLLM:
    """按预设脚本依次返回 complete() 结果，并记录每次调用参数。"""

    mock = False

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, messages, temperature=0.7, max_tokens=1200, tools=None):
        self.calls.append({"messages": [dict(item) for item in messages], "tools": tools})
        return self.replies.pop(0)


def test_search_impl_ranks_by_role_and_keywords():
    items = mcp_server._search("后端", "高并发 幂等", 2)
    assert items and items[0]["role"] == "Java后端工程师"
    assert "幂等" in " ".join(items[0]["tags"]) or "幂等" in items[0]["question"]
    assert len(items) <= 2
    assert mcp_server._search("AI应用开发工程师", "不存在的关键词zzz", 3) == []
    assert mcp_server._search("宇航员", "", 1)[0]["role"] == "通用岗位"
    # limit 超范围时被夹到 1~8
    assert len(mcp_server._search("产品经理", "", 99)) <= 8
    skill = mcp_server._role_skill("售前/招投标专员")
    assert skill["role_matched"] is True
    assert skill["focus"]


def test_mcp_client_lists_and_calls_tools(mcp_env):
    client = mcp_client.get_client()
    names = {item["name"] for item in client.list_tools()}
    assert {"search_questions", "get_role_skill"} <= names

    payload = json.loads(
        client.call_tool(
            "search_questions",
            {"job_role": "AI应用开发工程师", "query": "RAG", "limit": 2},
        )
    )
    assert payload["total"] >= 1
    assert payload["questions"][0]["role"] == "AI应用开发工程师"

    skill = json.loads(client.call_tool("get_role_skill", {"job_role": "前端"}))
    assert skill["role_name"] == "前端开发工程师"
    assert "组件设计" in " ".join(skill["focus"])


def test_openai_tools_and_prompt_hint(mcp_env):
    specs = tools.openai_tools()
    by_name = {item["function"]["name"]: item for item in specs}
    assert {"search_questions", "get_role_skill"} <= set(by_name)
    assert by_name["search_questions"]["type"] == "function"
    schema = by_name["search_questions"]["function"]["parameters"]
    assert "job_role" in schema["properties"]
    hint = tools.prompt_hint()
    assert "search_questions" in hint
    assert "JSON" in hint


def test_tool_loop_calls_mcp_and_returns_json(mcp_env, monkeypatch):
    monkeypatch.setenv("AGENT_TOOL_MAX_ROUNDS", "1")
    fake = _FakeLLM(
        [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "name": "search_questions",
                        "arguments": json.dumps(
                            {"job_role": "Java后端工程师", "query": "高并发", "limit": 1},
                            ensure_ascii=False,
                        ),
                    }
                ],
            },
            {
                "content": json.dumps(
                    {"question": "请结合项目讲讲高并发接口设计。"}, ensure_ascii=False
                ),
                "tool_calls": [],
            },
        ]
    )
    data = tools.chat_json_with_tools(
        fake,
        [{"role": "user", "content": "出第 2 题"}],
        temperature=0.5,
        max_tokens=300,
        log_extra={"user_id": "u1", "stage": "test"},
    )
    assert data["question"].startswith("请结合项目")
    assert len(fake.calls) == 2
    assert fake.calls[0]["tools"], "第一轮应带 tools"
    assert fake.calls[1]["tools"] is None, "最后一轮强制不带工具"
    second_messages = fake.calls[1]["messages"]
    assert second_messages[-1]["role"] == "tool"
    assert second_messages[-1]["tool_call_id"] == "call_1"
    assert "高并发" in second_messages[-1]["content"]
    assert any(
        item.get("role") == "assistant" and item.get("tool_calls") for item in second_messages
    )


def test_tool_loop_degrades_when_disabled(monkeypatch):
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "0")
    tools.reset_cache()
    assert tools.openai_tools() == []
    assert tools.prompt_hint() == ""
    fake = _FakeLLM([{"content": '{"question": "普通出题"}', "tool_calls": []}])
    assert tools.chat_json_with_tools(fake, [{"role": "user", "content": "x"}]) == {
        "question": "普通出题"
    }
    assert fake.calls[0]["tools"] is None


def test_tool_error_is_fed_back_to_model(monkeypatch):
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "1")

    class _FailingClient:
        def list_tools(self):
            return [
                {
                    "name": "search_questions",
                    "description": "题库检索",
                    "input_schema": {"type": "object", "properties": {}},
                }
            ]

        def call_tool(self, name, arguments=None):
            raise RuntimeError("boom")

    monkeypatch.setattr(mcp_client, "get_client", lambda: _FailingClient())
    tools.reset_cache()
    fake = _FakeLLM(
        [
            {
                "content": "",
                "tool_calls": [{"id": "c1", "name": "search_questions", "arguments": "{}"}],
            },
            {"content": '{"question": "降级题目"}', "tool_calls": []},
        ]
    )
    data = tools.chat_json_with_tools(fake, [{"role": "user", "content": "x"}])
    assert data == {"question": "降级题目"}
    tool_msg = fake.calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool"
    assert "调用失败" in tool_msg["content"]
    assert "boom" in tool_msg["content"]


def test_mcp_unavailable_falls_back_to_no_tools(monkeypatch):
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "1")
    attempts = {"count": 0}

    class _DownClient:
        def list_tools(self):
            attempts["count"] += 1
            raise RuntimeError("down")

    monkeypatch.setattr(mcp_client, "get_client", lambda: _DownClient())
    tools.reset_cache()
    assert tools.openai_tools() == []
    assert tools.openai_tools() == []
    # 失败后进入退避期，不重复尝试启动 MCP
    assert attempts["count"] == 1


def test_agent_real_start_uses_tool_calling(mcp_env):
    store.init_db()
    user_id = store.create_user("mcp_agent_user", security.hash_password("pass-123456"))["id"]
    fake = _FakeLLM(
        [
            {
                "content": "",
                "tool_calls": [
                    {
                        "id": "t1",
                        "name": "get_role_skill",
                        "arguments": json.dumps(
                            {"job_role": "AI应用开发工程师"}, ensure_ascii=False
                        ),
                    }
                ],
            },
            {
                "content": json.dumps(
                    {
                        "opening": "你好，欢迎参加本次面试。",
                        "first_question": "请介绍你做过的一个 RAG 项目。",
                    },
                    ensure_ascii=False,
                ),
                "tool_calls": [],
            },
        ]
    )
    agent = InterviewAgent(llm=fake)
    detail = agent.create_session(
        {
            "job_role": "AI应用开发工程师",
            "level": "中级",
            "interview_type": "技术面",
            "difficulty": "中等",
            "max_questions": 3,
            "resume_text": "",
            "jd_text": "",
        },
        user_id,
    )
    assert detail["session"]["status"] == "ongoing"
    assert [msg["content"] for msg in detail["messages"]] == [
        "你好，欢迎参加本次面试。",
        "请介绍你做过的一个 RAG 项目。",
    ]
    first_call = fake.calls[0]
    assert first_call["tools"]
    user_prompt = first_call["messages"][-1]["content"]
    assert "可用工具" in user_prompt
    assert "search_questions" in user_prompt
