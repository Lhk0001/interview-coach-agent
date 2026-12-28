"""HTTP 请求体模型（Pydantic）。"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    job_role: str = Field(default="AI应用开发工程师", max_length=50)
    level: str = "中级"
    interview_type: str = "综合面"
    difficulty: str = "中等"
    max_questions: int = Field(default=5, ge=3, le=10)
    resume_text: str = Field(default="", max_length=8000)
    jd_text: str = Field(default="", max_length=6000)
    # 选择已上传简历时传 resume_id（可选指定 version，不传用当前版本）；
    # 服务端会用该版本提取文本覆盖 resume_text，并记录来源快照。
    resume_id: str = Field(default="", max_length=32)
    resume_version: Optional[int] = Field(default=None, ge=1, le=1000)
    # 选择已上传 JD 文件时传 jd_id（可选 jd_version，不传用当前版本）；
    # 服务端会用该版本提取文本覆盖 jd_text（截断 6000 字），并记录来源快照。
    jd_id: str = Field(default="", max_length=32)
    jd_version: Optional[int] = Field(default=None, ge=1, le=1000)


class ResumeRenameIn(BaseModel):
    """简历重命名请求体。"""

    name: str = Field(min_length=1, max_length=120)


class SessionRenameIn(BaseModel):
    """会话重命名请求体。"""

    title: str = Field(min_length=1, max_length=120)


class AnswerIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)


class AuthIn(BaseModel):
    """注册 / 登录请求体（业务校验在路由内完成，返回统一中文 400）。"""

    username: str = Field(default="", max_length=64)
    password: str = Field(default="", max_length=128)


class ChangePasswordIn(BaseModel):
    """修改密码请求体：验证旧密码后更新哈希并撤销其他登录令牌。"""

    old_password: str = Field(default="", max_length=128)
    new_password: str = Field(default="", max_length=128)


class LlmConfigIn(BaseModel):
    """登录用户的自定义模型配置：按用户隔离保存，不写库、不落日志明文。"""

    api_key: str = Field(default="", max_length=300)
    base_url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
