from __future__ import annotations

from backend import store

SESSION_PAYLOAD = {
    "job_role": "AI应用开发工程师",
    "level": "中级",
    "interview_type": "综合面",
    "difficulty": "中等",
    "max_questions": 3,
}


def test_session_crud():
    store.init_db()
    session = store.create_session(SESSION_PAYLOAD)
    assert session["id"] and session["status"] == "created"
    assert session["title"] == "AI应用开发工程师 · 综合面"

    updated = store.update_session(session["id"], status="ongoing", current_index=1)
    assert updated["status"] == "ongoing" and updated["current_index"] == 1

    sessions = store.list_sessions()
    assert [item["id"] for item in sessions] == [session["id"]]

    assert store.delete_session(session["id"]) is True
    assert store.get_session(session["id"]) is None
    assert store.delete_session(session["id"]) is False


def test_evaluation_upsert_by_question():
    store.init_db()
    sid = store.create_session(SESSION_PAYLOAD)["id"]
    first = store.save_evaluation(
        sid,
        1,
        10,
        "题目",
        "回答",
        {
            "score": 50,
            "dimensions": {"专业准确性": 50},
            "strengths": ["a"],
            "weaknesses": ["b"],
            "reference_answer": "r",
            "verdict": "followup",
        },
    )
    second = store.save_evaluation(
        sid,
        1,
        11,
        "题目",
        "补充回答",
        {
            "score": 80,
            "dimensions": {"专业准确性": 80},
            "strengths": ["x"],
            "weaknesses": [],
            "reference_answer": "r",
            "verdict": "pass",
        },
    )
    evals = store.list_evaluations(sid)
    assert len(evals) == 1
    assert first["id"] == second["id"]
    assert evals[0]["score"] == 80
    assert evals[0]["message_id"] == 11
    assert evals[0]["dimensions"] == {"专业准确性": 80}
    assert evals[0]["verdict"] == "pass"


def test_delete_session_cascades_related_rows():
    store.init_db()
    sid = store.create_session(SESSION_PAYLOAD)["id"]
    store.add_message(sid, "interviewer", "q", "question", 1)
    store.save_evaluation(sid, 1, 1, "q", "a", {"score": 70, "dimensions": {}, "verdict": "pass"})
    store.save_report(sid, {"overall_score": 70, "summary": "s"})

    detail = store.get_session_detail(sid)
    assert detail["report"]["overall_score"] == 70
    assert len(detail["messages"]) == 1

    assert store.delete_session(sid) is True
    assert store.list_messages(sid) == []
    assert store.list_evaluations(sid) == []
    assert store.get_report(sid) is None
    assert store.get_session_detail(sid) is None
