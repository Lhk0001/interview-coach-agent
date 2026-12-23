"""HTTP 请求体模型（Pydantic）。"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    job_role: str = Field(default="AI应用开发工程师", max_length=50)
    level: str = "中级"
    interview_type: str = "综合面"
    difficulty: str = "中等"
    max_questions: int = Field(default=5, ge=3, le=10)
    resume_text: str = Field(default="", max_length=8000)
    jd_text: str = Field(default="", max_length=6000)


class AnswerIn(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
