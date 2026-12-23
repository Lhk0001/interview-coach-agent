from __future__ import annotations

import pytest

LONG_ANSWER = (
    "在项目中，我负责检索链路优化：首先用 BGE-M3 替换原有向量模型，使召回率从 72% 提升到 89%；"
    "其次引入重排序模型，Top5 命中率提升 12%；最后通过问题改写降低无答案比例，"
    "最终首答准确率提升了 15%，响应耗时控制在 1.2 秒内。"
)


@pytest.fixture()
def client(auth_client):
    return auth_client


def test_health_and_presets(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["mode"] == "mock"
    assert health["version"] == "0.6.0"

    presets = client.get("/api/presets").json()
    assert presets["roles"]
    assert presets["dimensions"] == ["专业准确性", "逻辑结构", "实践深度", "表达沟通", "岗位匹配"]
    assert presets["max_questions"] == {"min": 3, "max": 10, "default": 5}


def test_interview_api_flow(client):
    created = client.post(
        "/api/sessions",
        json={
            "job_role": "产品经理",
            "level": "中级",
            "interview_type": "行为面",
            "difficulty": "中等",
            "max_questions": 3,
        },
    )
    assert created.status_code == 201
    sid = created.json()["session"]["id"]

    res = client.post(f"/api/sessions/{sid}/answer", json={"content": "短回答"})
    assert res.status_code == 200
    assert res.json()["action"] == "followup"

    res = client.post(f"/api/sessions/{sid}/answer", json={"content": LONG_ANSWER})
    assert res.status_code == 200
    assert res.json()["action"] == "next"

    res = client.post(f"/api/sessions/{sid}/hint")
    assert res.status_code == 200 and res.json()["hint"]

    res = client.post(f"/api/sessions/{sid}/skip")  # 第 2 题 -> 第 3 题
    assert res.json()["action"] == "next"
    res = client.post(f"/api/sessions/{sid}/skip")  # 第 3 题 -> 结束
    assert res.json()["action"] == "finished"
    detail = res.json()["detail"]
    assert detail["session"]["status"] == "finished"
    assert detail["report"]

    listed = client.get("/api/sessions").json()["sessions"]
    assert [item["id"] for item in listed] == [sid]
    assert client.get(f"/api/sessions/{sid}").status_code == 200

    assert client.delete(f"/api/sessions/{sid}").status_code == 200
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    assert client.delete(f"/api/sessions/{sid}").status_code == 404


def test_rename_session(client):
    created = client.post("/api/sessions", json={"job_role": "算法工程师", "max_questions": 3})
    assert created.status_code == 201
    sid = created.json()["session"]["id"]

    # 空标题
    assert client.patch(f"/api/sessions/{sid}", json={"title": "   "}).status_code == 400

    # 正常重命名
    res = client.patch(f"/api/sessions/{sid}", json={"title": "我的算法岗模拟面试"})
    assert res.status_code == 200
    assert res.json()["session"]["title"] == "我的算法岗模拟面试"

    # 详情同步
    assert client.get(f"/api/sessions/{sid}").json()["session"]["title"] == "我的算法岗模拟面试"

    # 不存在的会话
    assert client.patch("/api/sessions/not-exist", json={"title": "x"}).status_code == 404


def test_export_report_markdown(client):
    created = client.post("/api/sessions", json={"job_role": "后端工程师", "max_questions": 3})
    sid = created.json()["session"]["id"]

    # 尚未生成报告时导出返回 404
    assert client.get(f"/api/sessions/{sid}/report/export").status_code == 404

    # 完成面试（跳过 3 题）
    for _ in range(3):
        client.post(f"/api/sessions/{sid}/skip")

    res = client.get(f"/api/sessions/{sid}/report/export")
    assert res.status_code == 200
    assert "text/markdown" in res.headers["content-type"]
    assert "attachment" in res.headers["content-disposition"]
    body = res.text
    assert "# 面试复盘报告" in body
    assert "综合得分" in body
    assert "维度评分" in body
    assert "逐题回顾" in body

    # 不存在的会话
    assert client.get("/api/sessions/not-exist/report/export").status_code == 404


def test_answer_stream_events(client):
    created = client.post("/api/sessions", json={"job_role": "测试工程师", "max_questions": 3})
    sid = created.json()["session"]["id"]

    res = client.post(f"/api/sessions/{sid}/answer/stream", json={"content": "短回答"})
    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    body = res.text
    assert "event: evaluation" in body
    assert "event: delta" in body
    assert "event: done" in body

    # 流式结束后，会话详情应与非流式回答一致（追问消息已落库）
    detail = client.get(f"/api/sessions/{sid}").json()
    assert any(msg["msg_type"] == "followup" for msg in detail["messages"])
    assert detail["session"]["followup_count"] == 1

    # 流式接口通过 error 事件返回业务错误（SSE 下 HTTP 状态仍为 200）
    err = client.post("/api/sessions/not-exist/answer/stream", json={"content": "x"})
    assert err.status_code == 200
    assert "event: error" in err.text
    assert "会话不存在" in err.text


def test_api_validation_errors(client):
    assert client.post("/api/sessions", json={"job_role": "   "}).status_code == 400
    assert client.post("/api/sessions/not-exist/answer", json={"content": "x"}).status_code == 404
    assert client.post("/api/sessions/not-exist/hint").status_code == 404

    sid = client.post("/api/sessions", json={}).json()["session"]["id"]
    assert client.post(f"/api/sessions/{sid}/answer", json={"content": ""}).status_code == 422
