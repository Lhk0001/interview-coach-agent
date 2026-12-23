from __future__ import annotations

import pytest

from backend import prompts, security, store
from backend.agent import AgentError, InterviewAgent

LONG_ANSWER = (
    "在项目中，我负责检索链路优化：首先用 BGE-M3 替换原有向量模型，使召回率从 72% 提升到 89%；"
    "其次引入重排序模型，Top5 命中率提升 12%；最后通过问题改写降低无答案比例，"
    "最终首答准确率提升了 15%，响应耗时控制在 1.2 秒内。"
)
SHORT_ANSWER = "做过 RAG 项目。"


@pytest.fixture()
def agent():
    store.init_db()
    return InterviewAgent()


@pytest.fixture()
def user_id():
    return store.create_user("agent_user", security.hash_password("pass-123456"))["id"]


def _create(agent: InterviewAgent, user_id: str, max_questions: int = 3):
    return agent.create_session(
        {
            "job_role": "AI应用开发工程师",
            "level": "中级",
            "interview_type": "综合面",
            "difficulty": "中等",
            "max_questions": max_questions,
            "resume_text": "",
            "jd_text": "",
        },
        user_id,
    )


def test_short_answer_triggers_followup_then_advances(agent, user_id):
    detail = _create(agent, user_id)
    sid = detail["session"]["id"]
    assert detail["session"]["status"] == "ongoing"
    assert detail["progress"] == {"current": 1, "total": 3, "followup_count": 0}
    assert [m["msg_type"] for m in detail["messages"]] == ["opening", "question"]

    res = agent.answer(sid, SHORT_ANSWER, user_id)
    assert res["action"] == "followup"
    assert res["evaluation"]["verdict"] == "followup"
    assert res["evaluation"]["score"] < 60
    assert res["detail"]["progress"]["current"] == 1
    assert res["detail"]["progress"]["followup_count"] == 1
    assert res["detail"]["messages"][-1]["msg_type"] == "followup"

    res = agent.answer(sid, LONG_ANSWER, user_id)
    assert res["action"] == "next"
    assert res["evaluation"]["verdict"] == "pass"
    assert res["detail"]["progress"] == {"current": 2, "total": 3, "followup_count": 0}
    assert len(res["detail"]["evaluations"]) == 1
    assert res["detail"]["messages"][-1]["msg_type"] == "question"


def test_flow_reaches_report_after_last_question(agent, user_id):
    sid = _create(agent, user_id)["session"]["id"]
    res = agent.answer(sid, LONG_ANSWER, user_id)  # 第 1 题 -> 第 2 题
    assert res["action"] == "next"
    res = agent.answer(sid, LONG_ANSWER, user_id)  # 第 2 题 -> 第 3 题
    assert res["action"] == "next"
    res = agent.answer(sid, LONG_ANSWER, user_id)  # 第 3 题 -> 结束并生成报告
    assert res["action"] == "finished"

    detail = res["detail"]
    assert detail["session"]["status"] == "finished"
    report = detail["report"]
    assert report["overall_score"] > 0
    assert set(report["dimensions"]) == set(prompts.DIMENSIONS)
    assert report["strengths"] and report["weaknesses"] and report["suggestions"]
    assert len(report["question_summaries"]) == 3

    with pytest.raises(AgentError) as exc:
        agent.answer(sid, LONG_ANSWER, user_id)
    assert exc.value.status_code == 400


def test_followup_limit_is_two(agent, user_id):
    sid = _create(agent, user_id)["session"]["id"]
    res = agent.answer(sid, SHORT_ANSWER, user_id)
    assert res["action"] == "followup"
    res = agent.answer(sid, SHORT_ANSWER, user_id)
    assert res["action"] == "followup"
    assert res["detail"]["progress"]["followup_count"] == 2

    res = agent.answer(sid, SHORT_ANSWER, user_id)  # 追问次数用尽，强制进入下一题
    assert res["evaluation"]["verdict"] == "pass"
    assert res["action"] == "next"
    assert res["detail"]["progress"]["followup_count"] == 0


def test_hint_skip_and_finish(agent, user_id):
    sid = _create(agent, user_id)["session"]["id"]

    hint_res = agent.hint(sid, user_id)
    assert hint_res["hint"]
    assert hint_res["detail"]["messages"][-1]["msg_type"] == "hint"

    res = agent.skip_question(sid, user_id)  # 跳过第 1 题 -> 第 2 题
    assert res["action"] == "next"
    assert res["detail"]["progress"]["current"] == 2
    assert res["detail"]["messages"][-1]["msg_type"] == "question"

    res = agent.finish(sid, user_id)
    assert res["detail"]["session"]["status"] == "finished"
    assert res["detail"]["report"]["overall_score"] == 0.0
    assert "没有完成任何题目" in res["detail"]["report"]["summary"]

    # 已结束的会话重复调用 finish 直接返回报告
    again = agent.finish(sid, user_id)
    assert again["detail"]["report"]["overall_score"] == 0.0


def test_error_cases(agent, user_id):
    with pytest.raises(AgentError) as exc:
        agent.answer("not-exist", "x", user_id)
    assert exc.value.status_code == 404

    with pytest.raises(AgentError) as exc:
        agent.hint("not-exist", user_id)
    assert exc.value.status_code == 404

    sid = _create(agent, user_id)["session"]["id"]
    with pytest.raises(AgentError) as exc:
        agent.answer(sid, "   ", user_id)
    assert exc.value.status_code == 400

    res = agent.finish(sid, user_id)
    assert res["detail"]["session"]["status"] == "finished"
    with pytest.raises(AgentError):
        agent.hint(sid, user_id)
    with pytest.raises(AgentError):
        agent.skip_question(sid, user_id)


def test_other_user_cannot_access_session(agent, user_id):
    other = store.create_user("other_user", security.hash_password("pass-123456"))["id"]
    sid = _create(agent, user_id)["session"]["id"]

    for call in (
        lambda: agent.answer(sid, LONG_ANSWER, other),
        lambda: agent.hint(sid, other),
        lambda: agent.skip_question(sid, other),
        lambda: agent.finish(sid, other),
        lambda: agent.get_detail(sid, other),
    ):
        with pytest.raises(AgentError) as exc:
            call()
        assert exc.value.status_code == 404
    assert agent.get_detail(sid, user_id)["session"]["status"] == "ongoing"


def test_normalize_evaluation_clamps_and_defaults():
    ev = InterviewAgent._normalize_evaluation(
        {
            "score": 150,
            "dimensions": {"专业准确性": "88", "逻辑结构": 70},
            "strengths": "表达清晰",
            "weaknesses": ["细节不足", ""],
            "verdict": "FOLLOWUP",
            "followup_question": " 请展开说说 ",
        }
    )
    assert ev["score"] == 100.0
    assert ev["dimensions"]["专业准确性"] == 88.0
    assert ev["dimensions"]["逻辑结构"] == 70.0
    assert ev["dimensions"]["实践深度"] == 100.0
    assert ev["strengths"] == ["表达清晰"]
    assert ev["weaknesses"] == ["细节不足"]
    assert ev["verdict"] == "followup"
    assert ev["followup_question"] == "请展开说说"

    ev = InterviewAgent._normalize_evaluation({})
    assert ev["score"] == 60.0
    assert ev["verdict"] == "pass"
    assert all(value == 60.0 for value in ev["dimensions"].values())
