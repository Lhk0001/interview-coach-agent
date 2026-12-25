"""简历上传 / 文本提取 / 源文件版本 / 新建面试引用简历 的接口测试。"""
from __future__ import annotations

import io
import os
import zipfile
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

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


def make_pdf(text: str = "Python FastAPI MySQL") -> bytes:
    """用 pypdf 生成含一行英文的最小 PDF（Helvetica 内置字体）。"""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
    )
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 150 Td ({text}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def make_docx(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    """用标准库构造只含 word/document.xml 的最小 .docx。"""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<w:document xmlns:w="{ns}"><w:body>',
    ]
    for text in paragraphs:
        parts.append(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>")
    if table:
        parts.append("<w:tbl>")
        for row in table:
            parts.append("<w:tr>")
            for cell in row:
                parts.append(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>")
            parts.append("</w:tr>")
        parts.append("</w:tbl>")
    parts.append("</w:body></w:document>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "".join(parts))
    return buffer.getvalue()


def upload(client: TestClient, filename: str, data: bytes, name: str = ""):
    form = {"name": name} if name else {}
    return client.post("/api/resumes", files={"file": (filename, data)}, data=form)


def upload_version(client: TestClient, resume_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/resumes/{resume_id}/versions", files={"file": (filename, data)}
    )


def resume_root() -> Path:
    return Path(os.environ["RESUME_DIR"])


@contextmanager
def second_user(username: str = "other_user"):
    """注册并返回另一个已登录的 TestClient（用于权限隔离）。"""
    from backend import main

    with TestClient(main.app) as client:
        res = client.post(
            "/api/auth/register",
            json={"username": username, "password": "other-pass-123"},
        )
        assert res.status_code == 201, res.text
        user_id = res.json()["user"]["id"]
        yield client, user_id


def test_upload_txt_extract_and_download(client):
    data = "张三｜后端工程师\n5 年经验，熟悉 FastAPI / MySQL / Redis。".encode("utf-8")
    res = upload(client, "我的简历.txt", data, name="后端简历")
    assert res.status_code == 201, res.text
    resume = res.json()["resume"]
    rid = resume["id"]
    assert resume["name"] == "后端简历"
    assert resume["current_version"] == 1 and resume["version_count"] == 1
    assert resume["current"]["filename"] == "我的简历.txt"
    assert resume["current"]["ext"] == "txt"
    assert resume["current"]["size_bytes"] == len(data)

    detail = client.get(f"/api/resumes/{rid}").json()["resume"]
    assert "熟悉 FastAPI / MySQL / Redis" in detail["text_content"]
    assert detail["current"]["text_chars"] == len(detail["text_content"])
    assert detail["versions"][0]["is_current"] is True

    listing = client.get("/api/resumes").json()
    assert [item["id"] for item in listing["resumes"]] == [rid]
    assert listing["limits"]["extensions"] == ["pdf", "docx", "txt", "md"]
    assert listing["limits"]["max_resumes"] == 10
    assert listing["resumes"][0]["versions"][0]["version"] == 1

    version_detail = client.get(f"/api/resumes/{rid}/versions/1").json()["version"]
    assert "熟悉 FastAPI / MySQL / Redis" in version_detail["text_content"]
    assert "stored_path" not in version_detail
    assert client.get(f"/api/resumes/{rid}/versions/9").status_code == 404

    # 源文件原样落盘（保留版本）
    stored = list(resume_root().rglob("v1-*.txt"))
    assert len(stored) == 1 and stored[0].read_bytes() == data

    down = client.get(f"/api/resumes/{rid}/versions/1/download")
    assert down.status_code == 200
    assert down.content == data
    assert down.headers["content-type"].startswith("text/plain")
    disposition = down.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert "%E6%88%91%E7%9A%84%E7%AE%80%E5%8E%86.txt" in disposition


def test_upload_pdf_and_docx_extract_text(client):
    pdf = upload(client, "resume.pdf", make_pdf("Python FastAPI MySQL"))
    assert pdf.status_code == 201, pdf.text
    pdf_id = pdf.json()["resume"]["id"]
    pdf_detail = client.get(f"/api/resumes/{pdf_id}").json()["resume"]
    assert pdf_detail["current"]["ext"] == "pdf"
    assert "Python FastAPI MySQL" in pdf_detail["text_content"]

    docx = upload(
        client,
        "张三-简历.docx",
        make_docx(
            ["张三 · 后端工程师", "熟悉 Python 与 FastAPI"],
            [["技能", "MySQL / Redis"]],
        ),
    )
    assert docx.status_code == 201, docx.text
    docx_id = docx.json()["resume"]["id"]
    docx_detail = client.get(f"/api/resumes/{docx_id}").json()["resume"]
    assert docx_detail["current"]["ext"] == "docx"
    assert "张三 · 后端工程师" in docx_detail["text_content"]
    assert "MySQL / Redis" in docx_detail["text_content"]
    assert docx_detail["current"]["filename"] == "张三-简历.docx"
    # 默认简历名取去掉扩展名的文件名
    assert docx_detail["name"] == "张三-简历"


def test_upload_new_version_keeps_old_source_and_switch_current(client):
    v1_bytes = "第一版简历：3 年经验".encode("utf-8")
    resume = upload(client, "简历.txt", v1_bytes).json()["resume"]
    rid = resume["id"]

    v2_bytes = make_docx(["第二版简历：5 年经验，主导过高并发项目"])
    res = upload_version(client, rid, "简历-2026.docx", v2_bytes)
    assert res.status_code == 201, res.text
    updated = res.json()["resume"]
    assert updated["current_version"] == 2
    assert updated["latest_version"] == 2
    assert updated["version_count"] == 2
    assert updated["current"]["filename"] == "简历-2026.docx"
    assert [v["version"] for v in updated["versions"]] == [1, 2]
    assert [v["is_current"] for v in updated["versions"]] == [False, True]

    # 两个版本的源文件都在，且下载内容各自对应
    assert client.get(f"/api/resumes/{rid}/versions/1/download").content == v1_bytes
    assert client.get(f"/api/resumes/{rid}/versions/2/download").content == v2_bytes
    assert len(list(resume_root().rglob("v1-*.txt"))) == 1
    assert len(list(resume_root().rglob("v2-*.docx"))) == 1

    # 切回第 1 版作为当前版本
    switched = client.post(f"/api/resumes/{rid}/versions/1/current")
    assert switched.status_code == 200, switched.text
    assert switched.json()["resume"]["current_version"] == 1
    detail = client.get(f"/api/resumes/{rid}").json()["resume"]
    assert "第一版简历" in detail["text_content"]
    assert detail["versions"][0]["is_current"] is True

    # 与最新版内容相同的文件不重复新增版本
    dup = upload_version(client, rid, "简历-again.docx", v2_bytes)
    assert dup.status_code == 400
    assert "相同" in dup.json()["detail"]
    assert len(list(resume_root().rglob("v3-*"))) == 0

    # 新版本继续递增，自动成为当前版本
    v3_bytes = "第三版：补充了开源项目经历".encode("utf-8")
    third = upload_version(client, rid, "简历-v3.txt", v3_bytes)
    assert third.status_code == 201, third.text
    assert third.json()["resume"]["current_version"] == 3
    assert third.json()["resume"]["version_count"] == 3

    # 请求不存在的版本 / 版本切换错误
    assert client.get(f"/api/resumes/{rid}/versions/99/download").status_code == 404
    assert client.post(f"/api/resumes/{rid}/versions/99/current").status_code == 400


def test_create_session_uses_selected_resume_version(client):
    v1 = "第一版：负责推荐系统召回优化".encode("utf-8")
    resume = upload(client, "简历-v1.txt", v1, name="推荐算法简历").json()["resume"]
    rid = resume["id"]
    upload_version(client, rid, "简历-v2.txt", "第二版：负责搜索排序与大模型应用".encode("utf-8"))

    # 不指定 version 时使用当前版本（v2）
    created = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_id": rid}
    )
    assert created.status_code == 201, created.text
    session = created.json()["session"]
    assert session["resume_id"] == rid
    assert session["resume_version"] == 2
    assert session["resume_name"] == "简历-v2.txt"
    assert "搜索排序与大模型应用" in session["resume_text"]
    sid = session["id"]

    # 明确选择旧版本 v1
    old = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_id": rid, "resume_version": 1}
    )
    assert old.status_code == 201, old.text
    old_session = old.json()["session"]
    assert old_session["resume_version"] == 1
    assert old_session["resume_name"] == "简历-v1.txt"
    assert "推荐系统召回优化" in old_session["resume_text"]
    assert "搜索排序" not in old_session["resume_text"]

    # 手动传入的 resume_text 会被所选简历的提取文本覆盖
    overridden = client.post(
        "/api/sessions",
        json={**SESSION_BASE, "resume_id": rid, "resume_version": 1, "resume_text": "手填内容"},
    )
    assert overridden.status_code == 201
    assert "手填内容" not in overridden.json()["session"]["resume_text"]

    # 简历超长内容只取前 8000 字进入会话
    long_bytes = ("很长的简历内容" * 3000).encode("utf-8")
    long_resume = upload(client, "long.txt", long_bytes).json()["resume"]
    assert long_resume["current"]["truncated"] is True
    assert long_resume["current"]["text_chars"] == 20000
    long_session = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_id": long_resume["id"]}
    )
    assert long_session.status_code == 201
    assert len(long_session.json()["session"]["resume_text"]) == 8000

    # 删除简历后：历史会话保留来源快照，新会话引用已删简历返回 404
    assert client.delete(f"/api/resumes/{rid}").status_code == 200
    kept = client.get(f"/api/sessions/{sid}").json()["session"]
    assert kept["resume_name"] == "简历-v2.txt"
    assert "搜索排序与大模型应用" in kept["resume_text"]
    gone = client.post("/api/sessions", json={**SESSION_BASE, "resume_id": rid})
    assert gone.status_code == 404

    # 不存在的版本
    other = upload(client, "x.txt", "内容".encode("utf-8")).json()["resume"]
    bad_version = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_id": other["id"], "resume_version": 9}
    )
    assert bad_version.status_code == 404


def test_manual_resume_text_still_works_without_resume_id(client):
    created = client.post(
        "/api/sessions", json={**SESSION_BASE, "resume_text": "手工粘贴的简历内容"}
    )
    assert created.status_code == 201
    session = created.json()["session"]
    assert session["resume_id"] == "" and session["resume_version"] is None
    assert session["resume_text"] == "手工粘贴的简历内容"


def test_resume_isolation_between_users(client):
    resume = upload(client, "私有简历.txt", "只属于第一个用户的简历".encode("utf-8")).json()["resume"]
    rid = resume["id"]
    with second_user() as (other, _):
        assert other.get("/api/resumes").json()["resumes"] == []
        assert other.get(f"/api/resumes/{rid}").status_code == 404
        assert other.get(f"/api/resumes/{rid}/versions/1").status_code == 404
        assert other.get(f"/api/resumes/{rid}/versions/1/download").status_code == 404
        assert other.patch(f"/api/resumes/{rid}", json={"name": "偷改"}).status_code == 404
        assert other.post(f"/api/resumes/{rid}/versions/1/current").status_code == 404
        assert upload_version(other, rid, "hack.txt", b"hack").status_code == 404
        assert other.delete(f"/api/resumes/{rid}").status_code == 404
        assert other.post("/api/sessions", json={**SESSION_BASE, "resume_id": rid}).status_code == 404

    # 原用户数据不受影响
    assert client.get(f"/api/resumes/{rid}").status_code == 200
    assert client.get(f"/api/resumes/{rid}/versions/1/download").content == "只属于第一个用户的简历".encode("utf-8")


def test_resume_rename_and_delete_cleanup(client):
    resume = upload(client, "原名.txt", "内容".encode("utf-8")).json()["resume"]
    rid = resume["id"]
    renamed = client.patch(f"/api/resumes/{rid}", json={"name": "  2026 后端简历  "})
    assert renamed.status_code == 200
    assert renamed.json()["resume"]["name"] == "2026 后端简历"
    assert client.patch(f"/api/resumes/{rid}", json={"name": "   "}).status_code == 400

    # 手动删掉磁盘上的源文件后下载给出明确错误
    stored = next(resume_root().rglob("v1-*.txt"))
    stored.unlink()
    missing = client.get(f"/api/resumes/{rid}/versions/1/download")
    assert missing.status_code == 404
    assert "源文件不存在" in missing.json()["detail"]

    assert client.delete(f"/api/resumes/{rid}").status_code == 200
    assert client.get("/api/resumes").json()["resumes"] == []
    assert client.get(f"/api/resumes/{rid}").status_code == 404
    assert client.delete(f"/api/resumes/{rid}").status_code == 404
    assert not list((resume_root()).rglob(f"{rid}"))


def test_upload_validation_errors(client, monkeypatch):
    assert upload(client, "resume.doc", b"legacy").status_code == 400
    assert "docx" in upload(client, "resume.doc", b"legacy").json()["detail"]
    assert upload(client, "resume.exe", b"MZ").status_code == 400
    assert upload(client, "resume", b"no ext").status_code == 400
    empty = upload(client, "empty.txt", b"")
    assert empty.status_code == 400 and "为空" in empty.json()["detail"]
    blank = upload(client, "blank.txt", b"   \n\n  ")
    assert blank.status_code == 400 and "有效文字" in blank.json()["detail"]
    bad_pdf = upload(client, "broken.pdf", b"not a pdf")
    assert bad_pdf.status_code == 400 and "PDF" in bad_pdf.json()["detail"]
    bad_docx = upload(client, "broken.docx", b"not a docx")
    assert bad_docx.status_code == 400 and "Word" in bad_docx.json()["detail"]

    monkeypatch.setenv("MAX_RESUME_BYTES", "1024")
    too_big = upload(client, "big.txt", ("a" * 2048).encode("utf-8"))
    assert too_big.status_code == 400
    assert "1 KB" in too_big.json()["detail"]
    assert client.get("/api/resumes").json()["resumes"] == []


def test_resume_and_version_limits(client, monkeypatch):
    monkeypatch.setenv("MAX_RESUMES_PER_USER", "1")
    first = upload(client, "only.txt", "第一份".encode("utf-8"))
    assert first.status_code == 201
    second = upload(client, "second.txt", "第二份".encode("utf-8"))
    assert second.status_code == 400
    assert "上限" in second.json()["detail"]
    # 超限失败后不留下孤儿源文件
    assert len(list(resume_root().rglob("v1-*.txt"))) == 1

    rid = first.json()["resume"]["id"]
    monkeypatch.setenv("MAX_RESUME_VERSIONS", "1")
    blocked = upload_version(client, rid, "v2.txt", "第二版".encode("utf-8"))
    assert blocked.status_code == 400
    assert "最多保留 1 个版本" in blocked.json()["detail"]
    assert len(list(resume_root().rglob("v2-*"))) == 0


def test_upload_route_requires_login():
    from backend import main

    with TestClient(main.app) as anonymous:
        assert anonymous.get("/api/resumes").status_code == 401
        assert upload(anonymous, "a.txt", b"abc").status_code == 401


def test_delete_account_removes_resume_files():
    from backend import main

    with TestClient(main.app) as fresh:
        registered = fresh.post(
            "/api/auth/register",
            json={"username": "resume_cleanup", "password": "cleanup-pass-123"},
        )
        assert registered.status_code == 201
        user_id = registered.json()["user"]["id"]
        resume = upload(fresh, "我的简历.txt", "个人敏感简历内容".encode("utf-8")).json()["resume"]
        stored_dir = resume_root() / user_id / resume["id"]
        assert stored_dir.is_dir() and any(stored_dir.iterdir())
        res = fresh.delete("/api/auth/account")
        assert res.status_code == 200
        assert not (resume_root() / user_id).exists()
