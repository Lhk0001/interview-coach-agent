"""JD（岗位描述）文件上传、按类型隔离、版本管理与新建面试引用 JD 的接口测试。"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SESSION_BASE = {
    "job_role": "AI应用开发工程师",
    "level": "中级",
    "interview_type": "综合面",
    "difficulty": "中等",
    "max_questions": 3,
}


@pytest.fixture()
def client(auth_client):
    return auth_client


def upload(
    client: TestClient,
    filename: str,
    data: bytes,
    *,
    name: str = "",
    kind: str | None = None,
):
    form = {}
    if name:
        form["name"] = name
    if kind is not None:
        form["kind"] = kind
    return client.post("/api/resumes", files={"file": (filename, data)}, data=form)


def upload_version(client: TestClient, doc_id: str, filename: str, data: bytes):
    return client.post(f"/api/resumes/{doc_id}/versions", files={"file": (filename, data)})


def resume_root() -> Path:
    return Path(os.environ["RESUME_DIR"])


@contextmanager
def second_user(username: str = "jd_other_user"):
    """注册并返回另一个已登录的 TestClient（用于权限隔离）。"""
    from backend import main

    with TestClient(main.app) as other:
        res = other.post(
            "/api/auth/register",
            json={"username": username, "password": "other-pass-123"},
        )
        assert res.status_code == 201, res.text
        yield other, res.json()["user"]["id"]


def test_upload_jd_and_list_by_kind(client):
    jd_bytes = "岗位职责：负责推荐系统排序模型\n任职要求：熟悉 Python / PyTorch".encode("utf-8")
    created = upload(client, "推荐算法JD.txt", jd_bytes, name="推荐算法 JD", kind="jd")
    assert created.status_code == 201, created.text
    jd = created.json()["resume"]
    jd_id = jd["id"]
    assert jd["kind"] == "jd"
    assert jd["name"] == "推荐算法 JD"
    assert jd["current_version"] == 1

    detail = client.get(f"/api/resumes/{jd_id}").json()["resume"]
    assert detail["kind"] == "jd"
    assert "推荐系统排序模型" in detail["text_content"]

    # 简历列表默认只返回简历，JD 需按 kind=jd 查询
    assert client.get("/api/resumes").json()["resumes"] == []
    jd_listing = client.get("/api/resumes", params={"kind": "jd"}).json()
    assert jd_listing["kind"] == "jd"
    assert [item["id"] for item in jd_listing["resumes"]] == [jd_id]
    assert jd_listing["limits"]["max_resumes"] == 10

    # JD 与简历互相不可见
    resume = upload(client, "简历.txt", "个人简历内容".encode("utf-8")).json()["resume"]
    assert resume["kind"] == "resume"
    assert [item["id"] for item in client.get("/api/resumes").json()["resumes"]] == [resume["id"]]
    assert [item["id"] for item in jd_listing["resumes"]] == [jd_id]

    # 下载与版本操作对 JD 同样可用
    down = client.get(f"/api/resumes/{jd_id}/versions/1/download")
    assert down.status_code == 200 and down.content == jd_bytes
    renamed = client.patch(f"/api/resumes/{jd_id}", json={"name": "2026 推荐算法 JD"})
    assert renamed.status_code == 200
    assert renamed.json()["resume"]["name"] == "2026 推荐算法 JD"


def test_create_session_uses_selected_jd_version(client):
    v1 = upload(client, "jd-v1.txt", "第一版 JD：熟悉 FastAPI".encode("utf-8"), kind="jd")
    assert v1.status_code == 201
    jd_id = v1.json()["resume"]["id"]

    v2_bytes = "第二版 JD：熟悉大模型应用开发与 RAG".encode("utf-8")
    res = upload_version(client, jd_id, "jd-v2.txt", v2_bytes)
    assert res.status_code == 201, res.text
    assert res.json()["resume"]["current_version"] == 2

    # 指定 JD 不传 version 时使用当前版本（v2）
    created = client.post("/api/sessions", json={**SESSION_BASE, "jd_id": jd_id})
    assert created.status_code == 201, created.text
    session = created.json()["session"]
    assert session["jd_id"] == jd_id
    assert session["jd_version"] == 2
    assert session["jd_name"] == "jd-v2.txt"
    assert "大模型应用开发与 RAG" in session["jd_text"]
    sid = session["id"]

    # 明确选择旧版本 v1，且手填 jd_text 会被覆盖
    old = client.post(
        "/api/sessions",
        json={**SESSION_BASE, "jd_id": jd_id, "jd_version": 1, "jd_text": "手填 JD"},
    )
    assert old.status_code == 201, old.text
    old_session = old.json()["session"]
    assert old_session["jd_version"] == 1
    assert old_session["jd_name"] == "jd-v1.txt"
    assert "熟悉 FastAPI" in old_session["jd_text"]
    assert "手填 JD" not in old_session["jd_text"]

    # JD 超过 6000 字时，会话只保留前 6000 字
    long_jd = upload(
        client, "long-jd.txt", ("岗位职责描述" * 3000).encode("utf-8"), kind="jd"
    ).json()["resume"]
    long_session = client.post("/api/sessions", json={**SESSION_BASE, "jd_id": long_jd["id"]})
    assert long_session.status_code == 201
    assert len(long_session.json()["session"]["jd_text"]) == 6000

    # 删除 JD 后：历史会话保留 JD 来源快照与文本；新会话引用已删 JD 返回 404
    assert client.delete(f"/api/resumes/{jd_id}").status_code == 200
    kept = client.get(f"/api/sessions/{sid}").json()["session"]
    assert kept["jd_name"] == "jd-v2.txt"
    assert "大模型应用开发与 RAG" in kept["jd_text"]
    gone = client.post("/api/sessions", json={**SESSION_BASE, "jd_id": jd_id})
    assert gone.status_code == 404

    # 版本不存在
    bad_version = client.post(
        "/api/sessions", json={**SESSION_BASE, "jd_id": long_jd["id"], "jd_version": 9}
    )
    assert bad_version.status_code == 404


def test_manual_jd_text_still_works_without_jd_id(client):
    created = client.post(
        "/api/sessions", json={**SESSION_BASE, "jd_text": "手工粘贴的岗位描述"}
    )
    assert created.status_code == 201
    session = created.json()["session"]
    assert session["jd_id"] == "" and session["jd_version"] is None
    assert session["jd_text"] == "手工粘贴的岗位描述"


def test_kind_validation_and_cross_kind_rejected(client):
    # 非法 kind 在列表与上传时都返回 400
    assert client.get("/api/resumes", params={"kind": "cover"}).status_code == 400
    bad_kind = upload(client, "a.txt", "内容".encode("utf-8"), kind="cover")
    assert bad_kind.status_code == 400
    assert "资料类型" in bad_kind.json()["detail"]
    assert client.get("/api/resumes", params={"kind": "jd"}).json()["resumes"] == []

    # 把 JD 当成简历引用、把简历当成 JD 引用都视为不存在
    jd_id = upload(client, "jd.txt", "岗位描述".encode("utf-8"), kind="jd").json()["resume"]["id"]
    resume_id = upload(client, "resume.txt", "简历内容".encode("utf-8")).json()["resume"]["id"]
    as_resume = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_id": jd_id}
    )
    assert as_resume.status_code == 404
    assert "简历" in as_resume.json()["detail"]
    as_jd = client.post("/api/sessions", json={**SESSION_BASE, "jd_id": resume_id})
    assert as_jd.status_code == 404
    assert "JD" in as_jd.json()["detail"]


def test_jd_limits_are_counted_per_kind(client, monkeypatch):
    monkeypatch.setenv("MAX_RESUMES_PER_USER", "1")
    assert upload(client, "简历.txt", "一份简历".encode("utf-8")).status_code == 201
    first_jd = upload(client, "jd1.txt", "第一份 JD".encode("utf-8"), kind="jd")
    assert first_jd.status_code == 201, first_jd.text
    second_jd = upload(client, "jd2.txt", "第二份 JD".encode("utf-8"), kind="jd")
    assert second_jd.status_code == 400
    assert "JD" in second_jd.json()["detail"] and "数量已达上限" in second_jd.json()["detail"]
    # 超限失败后不留下孤儿源文件（只有简历 1 个 + 第一份 JD 1 个）
    assert len(list(resume_root().rglob("v1-*.txt"))) == 2

    jd_id = first_jd.json()["resume"]["id"]
    monkeypatch.setenv("MAX_RESUME_VERSIONS", "1")
    blocked = upload_version(client, jd_id, "jd-v2.txt", "第二版 JD".encode("utf-8"))
    assert blocked.status_code == 400
    detail = blocked.json()["detail"]
    assert "JD" in detail and "最多保留 1 个版本" in detail
    assert len(list(resume_root().rglob("v2-*"))) == 0


def test_jd_isolation_between_users(client):
    jd = upload(client, "我的 JD.txt", "只属于第一个用户的岗位描述".encode("utf-8"), kind="jd")
    jd_id = jd.json()["resume"]["id"]
    with second_user() as (other, _):
        assert other.get("/api/resumes", params={"kind": "jd"}).json()["resumes"] == []
        assert other.get(f"/api/resumes/{jd_id}").status_code == 404
        assert other.get(f"/api/resumes/{jd_id}/versions/1").status_code == 404
        assert other.get(f"/api/resumes/{jd_id}/versions/1/download").status_code == 404
        assert other.patch(f"/api/resumes/{jd_id}", json={"name": "偷改"}).status_code == 404
        assert upload_version(other, jd_id, "hack.txt", b"hack").status_code == 404
        assert other.delete(f"/api/resumes/{jd_id}").status_code == 404
        assert other.post("/api/sessions", json={**SESSION_BASE, "jd_id": jd_id}).status_code == 404
    assert client.get(f"/api/resumes/{jd_id}").status_code == 200
    assert client.get(f"/api/resumes/{jd_id}/versions/1/download").content == (
        "只属于第一个用户的岗位描述".encode("utf-8")
    )


def test_jd_routes_require_login():
    from backend import main

    with TestClient(main.app) as anonymous:
        assert anonymous.get("/api/resumes", params={"kind": "jd"}).status_code == 401
        assert upload(anonymous, "jd.txt", b"abc", kind="jd").status_code == 401
