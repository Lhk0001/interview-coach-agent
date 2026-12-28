"""SQLAlchemy ORM 模型（MySQL 8 / InnoDB / utf8mb4）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 每张表的 MySQL 建表参数
MYSQL_TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


class UserModel(Base):
    """用户账号：密码仅存 scrypt 哈希，不存明文。"""

    __tablename__ = "users"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AuthTokenModel(Base):
    """登录令牌：只存 token 的 SHA-256 哈希，支持过期与登出撤销。"""

    __tablename__ = "auth_tokens"
    __table_args__ = MYSQL_TABLE_ARGS

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class SessionModel(Base):
    """面试会话：归属用户、配置、状态与进度。"""

    __tablename__ = "sessions"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    job_role: Mapped[str] = mapped_column(String(64), nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    interview_type: Mapped[str] = mapped_column(String(16), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    max_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    resume_text: Mapped[str] = mapped_column(Text, nullable=False)
    jd_text: Mapped[str] = mapped_column(Text, nullable=False)
    # 简历来源快照：引用哪份简历的哪个版本（简历删除后仍保留文件名 / 版本号与已提取文本）
    resume_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    resume_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    resume_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # 岗位 JD 来源快照：引用哪份已上传 JD 的哪个版本（JD 删除后仍保留文件名 / 版本号与文本）
    jd_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    jd_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    jd_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="created")
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    followup_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ResumeModel(Base):
    """候选人上传的文档：简历（kind=resume）或岗位 JD（kind=jd），可有多个文件版本。"""

    __tablename__ = "resumes"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="resume")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ResumeVersionModel(Base):
    """简历 / JD 版本：保留每次上传的源文件（stored_path）与提取后的文本（不可变）。"""

    __tablename__ = "resume_versions"
    __table_args__ = (
        UniqueConstraint("resume_id", "version", name="uq_resume_versions_resume_version"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    resume_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    filename: Mapped[str] = mapped_column(String(200), nullable=False)
    ext: Mapped[str] = mapped_column(String(8), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(255), nullable=False)
    text_content: Mapped[str] = mapped_column(
        Text().with_variant(LONGTEXT, "mysql"), nullable=False
    )
    text_chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MessageModel(Base):
    """对话消息流水：开场、题干、追问、回答、提示、跳过。"""

    __tablename__ = "messages"
    __table_args__ = MYSQL_TABLE_ARGS

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    msg_type: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    question_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class EvaluationModel(Base):
    """逐题评估：同一会话同一题号仅保留最新一条（唯一约束 + upsert）。"""

    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("session_id", "question_index", name="uq_evaluations_session_question"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_index: Mapped[int] = mapped_column(Integer, nullable=False)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    dimensions: Mapped[Any] = mapped_column(JSON, nullable=False)
    strengths: Mapped[Any] = mapped_column(JSON, nullable=False)
    weaknesses: Mapped[Any] = mapped_column(JSON, nullable=False)
    reference_answer: Mapped[str] = mapped_column(Text, nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False, default="pass")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ReportModel(Base):
    """面试复盘报告：每个会话一条。"""

    __tablename__ = "reports"
    __table_args__ = MYSQL_TABLE_ARGS

    session_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    dimensions: Mapped[Any] = mapped_column(JSON, nullable=False)
    strengths: Mapped[Any] = mapped_column(JSON, nullable=False)
    weaknesses: Mapped[Any] = mapped_column(JSON, nullable=False)
    suggestions: Mapped[Any] = mapped_column(JSON, nullable=False)
    question_summaries: Mapped[Any] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
