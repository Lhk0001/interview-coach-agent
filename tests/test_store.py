from __future__ import annotations

from backend import security, store

SESSION_PAYLOAD = {
    "job_role": "AI应用开发工程师",
    "level": "中级",
    "interview_type": "综合面",
    "difficulty": "中等",
    "max_questions": 3,
}


def _create_user(username: str = "store_user") -> str:
    return store.create_user(username, security.hash_password("pass-123456"))["id"]


def test_session_crud():
    store.init_db()
    user_id = _create_user()
    session = store.create_session(SESSION_PAYLOAD, user_id)
    assert session["id"] and session["status"] == "created"
    assert session["title"] == "AI应用开发工程师 · 综合面"

    updated = store.update_session(session["id"], user_id, status="ongoing", current_index=1)
    assert updated["status"] == "ongoing" and updated["current_index"] == 1

    sessions, total = store.list_sessions(user_id)
    assert [item["id"] for item in sessions] == [session["id"]]
    assert total == 1

    assert store.delete_session(session["id"], user_id) is True
    assert store.get_session(session["id"], user_id) is None
    assert store.delete_session(session["id"], user_id) is False


def test_sessions_are_isolated_by_user():
    store.init_db()
    alice = _create_user("alice_store")
    bob = _create_user("bob_store")
    session = store.create_session(SESSION_PAYLOAD, alice)
    sid = session["id"]

    assert store.get_session(sid, alice) is not None
    assert store.get_session(sid, bob) is None
    assert store.get_session_detail(sid, bob) is None
    bob_sessions, bob_total = store.list_sessions(bob)
    assert bob_sessions == [] and bob_total == 0
    assert store.update_session(sid, bob, status="finished") is None
    assert store.delete_session(sid, bob) is False
    assert store.get_session(sid, alice)["status"] == "created"


def test_list_sessions_pagination_and_search():
    store.init_db()
    user_id = _create_user()
    for i in range(5):
        payload = dict(SESSION_PAYLOAD)
        payload["job_role"] = f"测试岗位{i}"
        store.create_session(payload, user_id)

    page1, total = store.list_sessions(user_id, limit=2, offset=0)
    assert len(page1) == 2 and total == 5

    last_page, _ = store.list_sessions(user_id, limit=2, offset=4)
    assert len(last_page) == 1

    matched, matched_total = store.list_sessions(user_id, q="测试岗位2")
    assert matched_total == 1
    assert matched[0]["job_role"] == "测试岗位2"


def test_evaluation_upsert_by_question():
    store.init_db()
    user_id = _create_user()
    sid = store.create_session(SESSION_PAYLOAD, user_id)["id"]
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
    user_id = _create_user()
    sid = store.create_session(SESSION_PAYLOAD, user_id)["id"]
    store.add_message(sid, "interviewer", "q", "question", 1)
    store.save_evaluation(sid, 1, 1, "q", "a", {"score": 70, "dimensions": {}, "verdict": "pass"})
    store.save_report(sid, {"overall_score": 70, "summary": "s"})

    detail = store.get_session_detail(sid, user_id)
    assert detail["report"]["overall_score"] == 70
    assert len(detail["messages"]) == 1

    assert store.delete_session(sid, user_id) is True
    assert store.list_messages(sid) == []
    assert store.list_evaluations(sid) == []
    assert store.get_report(sid) is None
    assert store.get_session_detail(sid, user_id) is None
