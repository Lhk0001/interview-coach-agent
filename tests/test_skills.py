from __future__ import annotations

import pytest

from backend import prompts, skills
from backend.agent import InterviewAgent


@pytest.fixture()
def client(auth_client):
    return auth_client


def _session(**overrides):
    base = {
        "job_role": "售前/招投标专员",
        "level": "高级",
        "interview_type": "压力面",
        "difficulty": "困难",
        "max_questions": 5,
        "resume_text": "",
        "jd_text": "",
    }
    base.update(overrides)
    return base


def test_skill_packs_are_valid_and_complete():
    assert skills.validate() == []
    assert set(skills.roles()) >= {item["role"] for item in prompts.PRESETS}
    for name in skills.roles():
        weights = skills.dimension_weights(name)
        assert set(weights) == set(prompts.DIMENSIONS)
        assert sum(weights.values()) == 100
    assert len(skills.question_bank()) >= 60
    assert skills.GENERIC_ROLE in skills.roles()


def test_role_matching_exact_alias_and_fallback():
    assert skills.match_role("AI应用开发工程师")[0] == "AI应用开发工程师"
    assert skills.match_role("后端开发工程师")[0] == "Java后端工程师"
    assert skills.match_role("大模型算法工程师")[0] == "AI应用开发工程师"
    assert skills.match_role("售前工程师")[0] == "售前/招投标专员"
    name, pack = skills.match_role("宇航员")
    assert name == "通用岗位"
    assert pack["focus"]
    info = skills.resolve("宇航员")
    assert info["role_matched"] is False


def test_interview_type_and_level_fallback():
    assert "STAR" in skills.resolve("产品经理", "行为面", "中级")["type_guidance"]
    fallback = skills.resolve("产品经理", "不存在的类型", "不存在的级别")
    assert fallback["interview_type"] == skills.DEFAULT_INTERVIEW_TYPE
    assert fallback["level"] == skills.DEFAULT_LEVEL
    assert "综合" in fallback["type_guidance"]
    assert fallback["level_expectation"]


def test_prompt_includes_role_skill_and_type_strategy():
    session = _session()
    system = prompts.build_system_prompt(session)
    assert "【岗位技能包】" in system
    assert "匹配岗位方向：售前/招投标专员" in system
    assert "招标文件拆解与风险识别" in system
    assert "专业准确性 25%" in system
    assert "面试类型策略（压力面）" in system
    assert "候选人级别预期（高级）" in system
    assert "面试官提示：" in system

    eval_user = prompts.build_eval_messages(session, 1, "面试官：Q\n候选人：A", 2)[1]["content"]
    assert "岗位评分侧重" in eval_user
    assert "权重" in eval_user


def test_weighted_score_follows_role_weights():
    dims = {"专业准确性": 60, "逻辑结构": 95, "实践深度": 90, "表达沟通": 95, "岗位匹配": 90}
    ai = skills.weighted_score(dims, skills.dimension_weights("AI应用开发工程师"))
    general = skills.weighted_score(dims, skills.dimension_weights("通用岗位"))
    # 专业准确性权重 AI 岗位 35% > 通用岗位 15%，低分维度拖累更明显
    assert ai is not None and general is not None
    assert ai < general

    ev = InterviewAgent._normalize_evaluation(
        {"dimensions": dims, "verdict": "pass"},
        skills.dimension_weights("AI应用开发工程师"),
    )
    assert ev["score"] == ai
    # 不传权重时保持原逻辑（等权平均）
    ev_plain = InterviewAgent._normalize_evaluation({"dimensions": dims})
    assert ev_plain["score"] == round(sum(dims.values()) / len(dims), 1)
    assert skills.weighted_score({}, skills.dimension_weights("产品经理")) is None


def test_mock_questions_follow_role_skill_alias():
    java_bank = prompts.MOCK_QUESTIONS["Java后端工程师"]
    assert prompts.mock_questions_for("后端开发工程师") == java_bank
    assert prompts.mock_questions_for("大模型工程师") == prompts.MOCK_QUESTIONS["AI应用开发工程师"]
    generic_bank = prompts.MOCK_QUESTIONS["通用岗位"]
    assert prompts.mock_questions_for("宇航员") == generic_bank
    assert prompts.mock_questions_for("售前/招投标专员") == prompts.MOCK_QUESTIONS["售前/招投标专员"]


def test_presets_api_exposes_skill_guidance_and_tools(client, monkeypatch):
    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "1")
    res = client.get("/api/presets")
    assert res.status_code == 200
    body = res.json()
    roles = {item["role"]: item for item in body["roles"]}
    assert roles["AI应用开发工程师"]["focus"]
    assert "RAG 检索与生成链路设计" in roles["AI应用开发工程师"]["focus"]
    assert body["interview_type_guides"]["压力面"]
    assert body["level_guides"]["高级"]
    assert body["tools"] == {"enabled": True, "max_rounds": 2}
    assert set(body["dimensions"]) == set(prompts.DIMENSIONS)

    monkeypatch.setenv("AGENT_TOOLS_ENABLED", "0")
    assert client.get("/api/presets").json()["tools"]["enabled"] is False
