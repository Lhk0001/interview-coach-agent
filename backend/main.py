"""FastAPI 服务入口：接口路由、静态资源托管与启动。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, Callable, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, prompts, store
from .agent import AgentError, InterviewAgent
from .llm import build_llm
from .schemas import AnswerIn, SessionCreate


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    yield


app = FastAPI(title=config.APP_NAME, version=config.APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_agent: Optional[InterviewAgent] = None


def get_agent() -> InterviewAgent:
    """惰性初始化 Agent 单例（读取 .env、初始化数据库）。"""
    global _agent
    if _agent is None:
        store.init_db()
        _agent = InterviewAgent(build_llm())
    return _agent


def _run(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """统一把 AgentError 映射为带状态码的 HTTPException。"""
    try:
        return func(*args, **kwargs)
    except AgentError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ------------------------------ 接口路由 ------------------------------


@app.get("/api/health")
def health() -> Dict[str, Any]:
    agent = get_agent()
    return {
        "status": "ok",
        "mode": "mock" if agent.llm.mock else "api",
        "model": agent.llm.model,
        "version": config.APP_VERSION,
    }


@app.get("/api/presets")
def presets() -> Dict[str, Any]:
    return {
        "roles": prompts.PRESETS,
        "levels": prompts.LEVELS,
        "interview_types": prompts.INTERVIEW_TYPES,
        "difficulties": prompts.DIFFICULTIES,
        "dimensions": prompts.DIMENSIONS,
        "max_followups": prompts.MAX_FOLLOWUPS,
        "max_questions": {"min": 3, "max": 10, "default": 5},
    }


@app.post("/api/sessions", status_code=201)
def create_session(payload: SessionCreate) -> Dict[str, Any]:
    role = payload.job_role.strip()
    if not role:
        raise HTTPException(status_code=400, detail="岗位名称不能为空")
    data = payload.model_dump()
    data["job_role"] = role
    return _run(get_agent().create_session, data)


@app.get("/api/sessions")
def list_sessions() -> Dict[str, Any]:
    return {"sessions": store.list_sessions()}


@app.get("/api/sessions/{session_id}")
def session_detail(session_id: str) -> Dict[str, Any]:
    detail = store.get_session_detail(session_id)
    if not detail:
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    return detail


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str) -> Dict[str, Any]:
    if not store.delete_session(session_id):
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    return {"ok": True}


@app.post("/api/sessions/{session_id}/answer")
def answer(session_id: str, payload: AnswerIn) -> Dict[str, Any]:
    return _run(get_agent().answer, session_id, payload.content)


@app.post("/api/sessions/{session_id}/hint")
def hint(session_id: str) -> Dict[str, Any]:
    return _run(get_agent().hint, session_id)


@app.post("/api/sessions/{session_id}/skip")
def skip(session_id: str) -> Dict[str, Any]:
    return _run(get_agent().skip_question, session_id)


@app.post("/api/sessions/{session_id}/finish")
def finish(session_id: str) -> Dict[str, Any]:
    return _run(get_agent().finish, session_id)


# ------------------------------ 静态资源 ------------------------------


@app.get("/")
def index() -> Any:
    if config.FRONTEND_DIST.exists():
        return FileResponse(config.FRONTEND_DIST / "index.html")
    return {
        "message": "面试陪练 Agent 后端已启动。开发模式请访问前端 http://localhost:5173",
        "docs": "/docs",
    }


if config.FRONTEND_DIST.exists():
    app.mount(
        "/",
        StaticFiles(directory=str(config.FRONTEND_DIST), html=True),
        name="frontend",
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=config.app_host(),
        port=config.app_port(),
        reload=False,
    )
