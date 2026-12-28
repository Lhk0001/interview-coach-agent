"""数据持久化：会话、消息、评估与报告（MySQL + SQLAlchemy）。"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional, Tuple
from uuid import uuid4

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from . import config, db
from .models import (
    AuthTokenModel,
    EvaluationModel,
    MessageModel,
    ReportModel,
    ResumeModel,
    ResumeVersionModel,
    SessionModel,
    UserModel,
)

_SESSION_FIELDS = {
    "title",
    "job_role",
    "level",
    "interview_type",
    "difficulty",
    "max_questions",
    "resume_text",
    "jd_text",
    "resume_id",
    "resume_version",
    "resume_name",
    "jd_id",
    "jd_version",
    "jd_name",
    "status",
    "current_index",
    "followup_count",
}


def now() -> datetime:
    """当前时间（精确到秒，与接口返回的时间字符串一致）。"""
    return datetime.now().replace(microsecond=0)


def _fmt(value: Optional[datetime]) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


@contextmanager
def _scope() -> Iterator[Session]:
    with db.session_scope() as session:
        yield session


def init_db() -> None:
    """建表（幂等）。实际实现在 db.init_db。"""
    db.init_db()


# ------------------------------ 行 -> 字典 ------------------------------


def _session_dict(row: SessionModel) -> Dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "job_role": row.job_role,
        "level": row.level,
        "interview_type": row.interview_type,
        "difficulty": row.difficulty,
        "max_questions": int(row.max_questions),
        "resume_text": row.resume_text or "",
        "jd_text": row.jd_text or "",
        "resume_id": row.resume_id or "",
        "resume_version": int(row.resume_version) if row.resume_version else None,
        "resume_name": row.resume_name or "",
        "jd_id": row.jd_id or "",
        "jd_version": int(row.jd_version) if row.jd_version else None,
        "jd_name": row.jd_name or "",
        "status": row.status,
        "current_index": int(row.current_index),
        "followup_count": int(row.followup_count),
        "created_at": _fmt(row.created_at),
        "updated_at": _fmt(row.updated_at),
    }


def _message_dict(row: MessageModel) -> Dict[str, Any]:
    return {
        "id": int(row.id),
        "session_id": row.session_id,
        "role": row.role,
        "msg_type": row.msg_type,
        "content": row.content,
        "question_index": int(row.question_index),
        "created_at": _fmt(row.created_at),
    }


def _evaluation_dict(row: EvaluationModel) -> Dict[str, Any]:
    return {
        "id": int(row.id),
        "session_id": row.session_id,
        "question_index": int(row.question_index),
        "message_id": int(row.message_id),
        "question": row.question or "",
        "answer": row.answer or "",
        "score": float(row.score),
        "dimensions": row.dimensions or {},
        "strengths": row.strengths or [],
        "weaknesses": row.weaknesses or [],
        "reference_answer": row.reference_answer or "",
        "verdict": row.verdict,
        "created_at": _fmt(row.created_at),
    }


def _report_dict(row: ReportModel) -> Dict[str, Any]:
    return {
        "session_id": row.session_id,
        "overall_score": float(row.overall_score),
        "summary": row.summary or "",
        "dimensions": row.dimensions or {},
        "strengths": row.strengths or [],
        "weaknesses": row.weaknesses or [],
        "suggestions": row.suggestions or [],
        "question_summaries": row.question_summaries or [],
        "created_at": _fmt(row.created_at),
    }


# ------------------------------- users -------------------------------


def _user_dict(row: UserModel) -> Dict[str, Any]:
    return {
        "id": row.id,
        "username": row.username,
        "created_at": _fmt(row.created_at),
    }


def create_user(username: str, password_hash: str) -> Dict[str, Any]:
    """创建账号；用户名已存在时抛 ValueError（含并发唯一约束兜底）。"""
    ts = now()
    row = UserModel(
        id=uuid4().hex[:16],
        username=username,
        password_hash=password_hash,
        created_at=ts,
    )
    with _scope() as session:
        exists = session.scalars(
            select(UserModel).where(UserModel.username == username)
        ).first()
        if exists is not None:
            raise ValueError("用户名已存在，请更换一个")
        session.add(row)
        session.flush()
        return _user_dict(row)


def get_user(user_id: str) -> Optional[Dict[str, Any]]:
    with _scope() as session:
        row = session.get(UserModel, user_id)
        return _user_dict(row) if row else None


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    """认证内部使用：返回含 password_hash 的记录，禁止直接返回给接口。"""
    with _scope() as session:
        row = session.scalars(
            select(UserModel).where(UserModel.username == username)
        ).first()
        if row is None:
            return None
        return {
            "id": row.id,
            "username": row.username,
            "password_hash": row.password_hash,
            "created_at": _fmt(row.created_at),
        }


def update_user_password(user_id: str, password_hash: str) -> bool:
    """更新用户密码哈希；用户不存在返回 False。"""
    with _scope() as session:
        row = session.get(UserModel, user_id)
        if row is None:
            return False
        row.password_hash = password_hash
    return True


def delete_user(user_id: str) -> bool:
    """注销账号：显式清理会话/消息/评估/报告与登录令牌后删除用户，返回是否成功。

    显式逐层删除而非仅依赖外键级联，保证在旧库外键迁移失败的情况下也能彻底清理。
    """
    with _scope() as session:
        user = session.get(UserModel, user_id)
        if user is None:
            return False
        session_ids = select(SessionModel.id).where(SessionModel.user_id == user_id)
        session.execute(delete(ReportModel).where(ReportModel.session_id.in_(session_ids)))
        session.execute(delete(EvaluationModel).where(EvaluationModel.session_id.in_(session_ids)))
        session.execute(delete(MessageModel).where(MessageModel.session_id.in_(session_ids)))
        session.execute(delete(SessionModel).where(SessionModel.user_id == user_id))
        resume_ids = select(ResumeModel.id).where(ResumeModel.user_id == user_id)
        session.execute(
            delete(ResumeVersionModel).where(ResumeVersionModel.resume_id.in_(resume_ids))
        )
        session.execute(delete(ResumeModel).where(ResumeModel.user_id == user_id))
        session.execute(delete(AuthTokenModel).where(AuthTokenModel.user_id == user_id))
        session.delete(user)
    return True


def create_auth_token(user_id: str, token_hash: str, expires_at: datetime) -> None:
    row = AuthTokenModel(
        token_hash=token_hash,
        user_id=user_id,
        expires_at=expires_at,
        created_at=now(),
    )
    with _scope() as session:
        session.add(row)


def delete_auth_token(token_hash: str) -> None:
    with _scope() as session:
        row = session.get(AuthTokenModel, token_hash)
        if row is not None:
            session.delete(row)


def delete_expired_tokens() -> int:
    """清理已过期登录令牌，返回删除条数。"""
    with _scope() as session:
        rows = session.scalars(
            select(AuthTokenModel).where(AuthTokenModel.expires_at <= now())
        ).all()
        for row in rows:
            session.delete(row)
        return len(rows)


def delete_user_tokens(user_id: str, keep_token_hash: Optional[str] = None) -> int:
    """删除某用户的登录令牌（可保留指定令牌，用于改密后踢出其他设备），返回删除条数。"""
    with _scope() as session:
        rows = session.scalars(
            select(AuthTokenModel).where(AuthTokenModel.user_id == user_id)
        ).all()
        removed = 0
        for row in rows:
            if keep_token_hash and row.token_hash == keep_token_hash:
                continue
            session.delete(row)
            removed += 1
        return removed


def get_user_by_token(token_hash: str) -> Optional[Dict[str, Any]]:
    """按令牌哈希查登录用户（校验过期时间）；无效/过期返回 None。"""
    with _scope() as session:
        row = session.scalars(
            select(UserModel)
            .join(AuthTokenModel, AuthTokenModel.user_id == UserModel.id)
            .where(
                AuthTokenModel.token_hash == token_hash,
                AuthTokenModel.expires_at > now(),
            )
        ).first()
        return _user_dict(row) if row else None


# ----------------------------- sessions -----------------------------


def create_session(data: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    ts = now()
    row = SessionModel(
        id=uuid4().hex[:12],
        user_id=user_id,
        title=data.get("title") or f"{data['job_role']} · {data['interview_type']}",
        job_role=data["job_role"],
        level=data["level"],
        interview_type=data["interview_type"],
        difficulty=data["difficulty"],
        max_questions=int(data["max_questions"]),
        resume_text=data.get("resume_text") or "",
        jd_text=data.get("jd_text") or "",
        resume_id=data.get("resume_id") or None,
        resume_version=int(data["resume_version"]) if data.get("resume_version") else None,
        resume_name=data.get("resume_name") or None,
        jd_id=data.get("jd_id") or None,
        jd_version=int(data["jd_version"]) if data.get("jd_version") else None,
        jd_name=data.get("jd_name") or None,
        status=data.get("status") or "created",
        current_index=0,
        followup_count=0,
        created_at=ts,
        updated_at=ts,
    )
    with _scope() as session:
        session.add(row)
        session.flush()
        result = _session_dict(row)
    return result


def get_session(session_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """按会话 id + 归属用户查询；他人会话与不存在同样返回 None。"""
    with _scope() as session:
        row = session.get(SessionModel, session_id)
        if row is None or row.user_id != user_id:
            return None
        return _session_dict(row)


def list_sessions(
    user_id: str, limit: int = 20, offset: int = 0, q: str = ""
) -> Tuple[List[Dict[str, Any]], int]:
    """分页 + 关键词搜索（标题 / 岗位 / 面试类型模糊匹配），返回 (列表, 总数)。"""
    conditions = [SessionModel.user_id == user_id]
    keyword = (q or "").strip()
    if keyword:
        like = f"%{keyword}%"
        conditions.append(
            or_(
                SessionModel.title.like(like),
                SessionModel.job_role.like(like),
                SessionModel.interview_type.like(like),
            )
        )
    with _scope() as session:
        total = session.scalars(
            select(func.count()).select_from(SessionModel).where(*conditions)
        ).one()
        rows = session.scalars(
            select(SessionModel)
            .where(*conditions)
            .order_by(SessionModel.updated_at.desc(), SessionModel.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [_session_dict(row) for row in rows], int(total)


def update_session(session_id: str, user_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    updates = {key: value for key, value in fields.items() if key in _SESSION_FIELDS}
    with _scope() as session:
        row = session.get(SessionModel, session_id)
        if row is None or row.user_id != user_id:
            return None
        if updates:
            for key, value in updates.items():
                setattr(row, key, value)
            row.updated_at = now()
        return _session_dict(row)


def delete_session(session_id: str, user_id: str) -> bool:
    """删除会话；messages / evaluations / reports 依赖 InnoDB 外键级联删除。"""
    with _scope() as session:
        row = session.get(SessionModel, session_id)
        if row is None or row.user_id != user_id:
            return False
        session.delete(row)
    return True


# ----------------------------- messages -----------------------------


def add_message(
    session_id: str,
    role: str,
    content: str,
    msg_type: str = "text",
    question_index: int = 0,
) -> Dict[str, Any]:
    ts = now()
    row = MessageModel(
        session_id=session_id,
        role=role,
        msg_type=msg_type,
        content=content,
        question_index=int(question_index),
        created_at=ts,
    )
    with _scope() as session:
        session.add(row)
        session.execute(
            update(SessionModel).where(SessionModel.id == session_id).values(updated_at=ts)
        )
        session.flush()
        result = _message_dict(row)
    return result


def get_message(message_id: int) -> Optional[Dict[str, Any]]:
    with _scope() as session:
        row = session.get(MessageModel, int(message_id))
        return _message_dict(row) if row else None


def delete_message(message_id: int) -> None:
    with _scope() as session:
        row = session.get(MessageModel, int(message_id))
        if row is not None:
            session.delete(row)


def list_messages(session_id: str) -> List[Dict[str, Any]]:
    with _scope() as session:
        rows = session.scalars(
            select(MessageModel)
            .where(MessageModel.session_id == session_id)
            .order_by(MessageModel.id.asc())
        ).all()
        return [_message_dict(row) for row in rows]


# ---------------------------- evaluations ----------------------------


def save_evaluation(
    session_id: str,
    question_index: int,
    message_id: int,
    question: str,
    answer: str,
    evaluation: Dict[str, Any],
) -> Dict[str, Any]:
    """按 (session_id, question_index) upsert：MySQL ON DUPLICATE KEY UPDATE。"""
    values = {
        "session_id": session_id,
        "question_index": int(question_index),
        "message_id": int(message_id),
        "question": question or "",
        "answer": answer or "",
        "score": float(evaluation.get("score", 0)),
        "dimensions": evaluation.get("dimensions") or {},
        "strengths": list(evaluation.get("strengths") or []),
        "weaknesses": list(evaluation.get("weaknesses") or []),
        "reference_answer": evaluation.get("reference_answer") or "",
        "verdict": evaluation.get("verdict") or "pass",
        "created_at": now(),
    }
    stmt = mysql_insert(EvaluationModel).values(**values)
    stmt = stmt.on_duplicate_key_update(
        message_id=stmt.inserted.message_id,
        question=stmt.inserted.question,
        answer=stmt.inserted.answer,
        score=stmt.inserted.score,
        dimensions=stmt.inserted.dimensions,
        strengths=stmt.inserted.strengths,
        weaknesses=stmt.inserted.weaknesses,
        reference_answer=stmt.inserted.reference_answer,
        verdict=stmt.inserted.verdict,
        created_at=stmt.inserted.created_at,
    )
    with _scope() as session:
        session.execute(stmt)
    return get_evaluation(session_id, question_index)  # type: ignore[return-value]


def get_evaluation(session_id: str, question_index: int) -> Optional[Dict[str, Any]]:
    with _scope() as session:
        row = session.scalars(
            select(EvaluationModel).where(
                EvaluationModel.session_id == session_id,
                EvaluationModel.question_index == int(question_index),
            )
        ).first()
        return _evaluation_dict(row) if row else None


def list_evaluations(session_id: str) -> List[Dict[str, Any]]:
    with _scope() as session:
        rows = session.scalars(
            select(EvaluationModel)
            .where(EvaluationModel.session_id == session_id)
            .order_by(EvaluationModel.question_index.asc())
        ).all()
        return [_evaluation_dict(row) for row in rows]


# ------------------------------ reports ------------------------------


def save_report(session_id: str, report: Dict[str, Any]) -> Dict[str, Any]:
    """保存报告（session_id 主键：不存在则插入，存在则更新）。"""
    row = ReportModel(
        session_id=session_id,
        overall_score=float(report.get("overall_score", 0)),
        summary=report.get("summary") or "",
        dimensions=report.get("dimensions") or {},
        strengths=list(report.get("strengths") or []),
        weaknesses=list(report.get("weaknesses") or []),
        suggestions=list(report.get("suggestions") or []),
        question_summaries=list(report.get("question_summaries") or []),
        created_at=now(),
    )
    with _scope() as session:
        session.merge(row)
    return get_report(session_id)  # type: ignore[return-value]


def get_report(session_id: str) -> Optional[Dict[str, Any]]:
    with _scope() as session:
        row = session.get(ReportModel, session_id)
        return _report_dict(row) if row else None


# ------------------------------ resumes ------------------------------


def _version_dict(row: ResumeVersionModel) -> Dict[str, Any]:
    return {
        "version": int(row.version),
        "filename": row.filename,
        "ext": row.ext,
        "mime_type": row.mime_type,
        "size_bytes": int(row.size_bytes),
        "sha256": row.sha256,
        "text_chars": int(row.text_chars),
        "truncated": bool(row.truncated),
        "created_at": _fmt(row.created_at),
    }


def _resume_dict(row: ResumeModel, versions: List[ResumeVersionModel]) -> Dict[str, Any]:
    current = next((item for item in versions if item.version == row.current_version), None)
    latest = versions[-1] if versions else None
    return {
        "id": row.id,
        "kind": row.kind or "resume",
        "name": row.name,
        "current_version": int(row.current_version),
        "latest_version": int(latest.version) if latest else 0,
        "version_count": len(versions),
        "created_at": _fmt(row.created_at),
        "updated_at": _fmt(row.updated_at),
        "current": _version_dict(current) if current else None,
        "latest": _version_dict(latest) if latest else None,
    }


def _load_versions(session: Session, resume_ids: List[str]) -> Dict[str, List[ResumeVersionModel]]:
    if not resume_ids:
        return {}
    rows = session.scalars(
        select(ResumeVersionModel)
        .where(ResumeVersionModel.resume_id.in_(resume_ids))
        .order_by(ResumeVersionModel.version.asc())
    ).all()
    grouped: Dict[str, List[ResumeVersionModel]] = {}
    for row in rows:
        grouped.setdefault(row.resume_id, []).append(row)
    return grouped


def list_resumes(user_id: str, kind: str = "resume") -> List[Dict[str, Any]]:
    """当前用户指定类型（简历 / JD）的文档列表（按更新时间倒序），每项带版本概要。"""
    with _scope() as session:
        rows = session.scalars(
            select(ResumeModel)
            .where(ResumeModel.user_id == user_id, ResumeModel.kind == kind)
            .order_by(ResumeModel.updated_at.desc(), ResumeModel.id.desc())
        ).all()
        grouped = _load_versions(session, [row.id for row in rows])
        items = []
        for row in rows:
            versions = grouped.get(row.id, [])
            item = _resume_dict(row, versions)
            item["versions"] = [
                {**_version_dict(ver), "is_current": ver.version == row.current_version}
                for ver in versions
            ]
            items.append(item)
        return items


def get_resume(resume_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    """简历详情：含全部版本元数据与当前版本的提取文本；他人简历返回 None。"""
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id:
            return None
        versions = _load_versions(session, [resume_id]).get(resume_id, [])
        result = _resume_dict(row, versions)
        result["versions"] = [
            {**_version_dict(item), "is_current": item.version == row.current_version}
            for item in versions
        ]
        current = next((item for item in versions if item.version == row.current_version), None)
        result["text_content"] = current.text_content if current else ""
        return result


def get_resume_version(
    resume_id: str, user_id: str, version: int
) -> Optional[Dict[str, Any]]:
    """取某份简历的指定版本（含源文件路径与提取文本）；他人 / 不存在返回 None。"""
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id or int(version) <= 0:
            return None
        item = session.scalars(
            select(ResumeVersionModel).where(
                ResumeVersionModel.resume_id == resume_id,
                ResumeVersionModel.version == int(version),
            )
        ).first()
        if item is None:
            return None
        return {
            **_version_dict(item),
            "resume_id": resume_id,
            "stored_path": item.stored_path,
            "text_content": item.text_content or "",
        }


def create_resume(
    user_id: str,
    name: str,
    *,
    kind: str = "resume",
    resume_id: str = "",
    filename: str,
    ext: str,
    mime_type: str,
    size_bytes: int,
    sha256: str,
    stored_path: str,
    text_content: str,
    truncated: bool,
) -> Dict[str, Any]:
    """新建上传文档（简历 / JD 的第 1 版）；超出该类型数量上限时抛 ValueError。

    ``resume_id`` 由调用方传入（与源文件存储目录一致），缺省时自动生成；
    ``kind`` 区分简历与 JD，数量上限按类型分别计数。
    """
    ts = now()
    resume_id = resume_id or uuid4().hex[:12]
    label = "JD" if kind == "jd" else "简历"
    with _scope() as session:
        count = session.scalars(
            select(func.count())
            .select_from(ResumeModel)
            .where(ResumeModel.user_id == user_id, ResumeModel.kind == kind)
        ).one()
        if int(count) >= config.max_resumes_per_user():
            raise ValueError(
                f"{label}数量已达上限（{config.max_resumes_per_user()} 份），请先删除不用的{label}"
            )
        session.add(
            ResumeModel(
                id=resume_id,
                user_id=user_id,
                kind=kind,
                name=(name or "").strip()[:120]
                or filename[:120]
                or ("未命名 JD" if kind == "jd" else "未命名简历"),
                current_version=1,
                created_at=ts,
                updated_at=ts,
            )
        )
        session.add(
            ResumeVersionModel(
                resume_id=resume_id,
                version=1,
                filename=filename[:200],
                ext=ext,
                mime_type=mime_type,
                size_bytes=int(size_bytes),
                sha256=sha256,
                stored_path=stored_path,
                text_content=text_content,
                text_chars=len(text_content),
                truncated=bool(truncated),
                created_at=ts,
            )
        )
    return get_resume(resume_id, user_id)  # type: ignore[return-value]


def add_resume_version(
    resume_id: str,
    user_id: str,
    *,
    version: int,
    filename: str,
    ext: str,
    mime_type: str,
    size_bytes: int,
    sha256: str,
    stored_path: str,
    text_content: str,
    truncated: bool,
) -> Optional[Dict[str, Any]]:
    """为简历追加新版本并设为当前版本。

    简历不存在 / 非本人返回 None；与最新版内容相同、版本号过期或超出上限抛 ValueError。
    """
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id:
            return None
        versions = _load_versions(session, [resume_id]).get(resume_id, [])
        latest = versions[-1] if versions else None
        if latest is not None and latest.sha256 == sha256:
            raise ValueError("新版本与最新版本内容相同，无需重复上传")
        expected = (latest.version + 1) if latest is not None else 1
        if int(version) != expected:
            raise ValueError("简历版本已更新，请刷新后重试")
        if len(versions) >= config.max_resume_versions():
            label = "JD" if row.kind == "jd" else "简历"
            raise ValueError(
                f"该{label}最多保留 {config.max_resume_versions()} 个版本，如需继续更新请删除重建"
            )
        ts = now()
        session.add(
            ResumeVersionModel(
                resume_id=resume_id,
                version=int(version),
                filename=filename[:200],
                ext=ext,
                mime_type=mime_type,
                size_bytes=int(size_bytes),
                sha256=sha256,
                stored_path=stored_path,
                text_content=text_content,
                text_chars=len(text_content),
                truncated=bool(truncated),
                created_at=ts,
            )
        )
        row.current_version = int(version)
        row.updated_at = ts
    return get_resume(resume_id, user_id)


def set_resume_current_version(
    resume_id: str, user_id: str, version: int
) -> Optional[Dict[str, Any]]:
    """切换简历当前使用的版本；简历不存在返回 None，版本不存在抛 ValueError。"""
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id:
            return None
        exists = session.scalars(
            select(ResumeVersionModel).where(
                ResumeVersionModel.resume_id == resume_id,
                ResumeVersionModel.version == int(version),
            )
        ).first()
        if exists is None:
            label = "JD" if row.kind == "jd" else "简历"
            raise ValueError(f"该{label}版本不存在")
        if row.current_version != int(version):
            row.current_version = int(version)
            row.updated_at = now()
    return get_resume(resume_id, user_id)


def rename_resume(resume_id: str, user_id: str, name: str) -> Optional[Dict[str, Any]]:
    """重命名简历；他人简历返回 None。"""
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id:
            return None
        row.name = name.strip()[:120]
        row.updated_at = now()
    return get_resume(resume_id, user_id)


def delete_resume(resume_id: str, user_id: str) -> bool:
    """删除简历及其全部版本记录（源文件由调用方清理）；不存在 / 非本人返回 False。"""
    with _scope() as session:
        row = session.get(ResumeModel, resume_id)
        if row is None or row.user_id != user_id:
            return False
        session.execute(
            delete(ResumeVersionModel).where(ResumeVersionModel.resume_id == resume_id)
        )
        session.delete(row)
    return True


# ------------------------------ 聚合读 ------------------------------


def get_session_detail(session_id: str, user_id: str) -> Optional[Dict[str, Any]]:
    session = get_session(session_id, user_id)
    if not session:
        return None
    return {
        "session": session,
        "messages": list_messages(session_id),
        "evaluations": list_evaluations(session_id),
        "report": get_report(session_id),
        "progress": {
            "current": int(session["current_index"]),
            "total": int(session["max_questions"]),
            "followup_count": int(session["followup_count"]),
        },
    }
