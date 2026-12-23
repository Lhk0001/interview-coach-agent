"""FastAPI 服务入口：接口路由、静态资源托管、访问日志与启动。"""
from __future__ import annotations

import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, Callable, Dict, Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, db, prompts, store
from .agent import AgentError, InterviewAgent
from .llm import build_llm
from .logging_config import (
    REQUEST_ID_HEADER,
    normalize_request_id,
    reset_request_id,
    set_request_id,
    setup_logging,
)
from .schemas import AnswerIn, SessionCreate

logger = logging.getLogger(__name__)

_SESSION_ID_PATTERN = re.compile(r"^/api/sessions/([^/]+)")


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    logger.info(
        "应用启动",
        extra={
            "app": config.APP_NAME,
            "version": config.APP_VERSION,
            "log_level": config.log_level(),
            "log_format": config.log_format(),
        },
    )
    try:
        store.init_db()
    except Exception:
        logger.critical("数据库初始化失败，服务无法启动", exc_info=True)
        raise
    yield
    logger.info("应用关闭")


app = FastAPI(title=config.APP_NAME, version=config.APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[REQUEST_ID_HEADER],
)


def _log_access(request: Request, status_code: int, start: float) -> None:
    """输出访问日志：2xx INFO、4xx WARNING、5xx ERROR；健康检查降为 DEBUG 避免刷屏。"""
    fields: Dict[str, Any] = {
        "method": request.method,
        "path": request.url.path,
        "status": status_code,
        "duration_ms": round((time.perf_counter() - start) * 1000, 1),
        "client": request.client.host if request.client else "-",
    }
    match = _SESSION_ID_PATTERN.match(request.url.path)
    if match:
        fields["session_id"] = match.group(1)
    if status_code >= 500:
        logger.error("请求完成", extra=fields)
    elif status_code >= 400:
        logger.warning("请求完成", extra=fields)
    elif request.url.path == "/api/health":
        logger.debug("请求完成", extra=fields)
    else:
        logger.info("请求完成", extra=fields)


@app.middleware("http")
async def access_log_middleware(request: Request, call_next: Any) -> Response:
    """绑定请求 ID、统计耗时、记录访问日志，并兜底未捕获异常。"""
    request_id = normalize_request_id(request.headers.get(REQUEST_ID_HEADER))
    token = set_request_id(request_id)
    start = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "请求处理出现未捕获异常",
                extra={"method": request.method, "path": request.url.path},
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "服务器内部错误，请稍后重试"},
            )
        response.headers[REQUEST_ID_HEADER] = request_id
        _log_access(request, response.status_code, start)
        return response
    finally:
        reset_request_id(token)


_agent: Optional[InterviewAgent] = None


def get_agent() -> InterviewAgent:
    """惰性初始化 Agent 单例（读取 .env、初始化数据库）。"""
    global _agent
    if _agent is None:
        store.init_db()
        llm = build_llm()
        _agent = InterviewAgent(llm)
        logger.info(
            "Agent 初始化完成",
            extra={
                "llm_mode": "mock" if llm.mock else "api",
                "model": llm.model,
                "database": db.safe_database_url(),
            },
        )
    return _agent


def _run(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """统一把 AgentError 映射为带状态码的 HTTPException，并记录失败日志。"""
    try:
        return func(*args, **kwargs)
    except AgentError as exc:
        fields: Dict[str, Any] = {
            "operation": getattr(func, "__name__", str(func)),
            "status": exc.status_code,
            "error": str(exc),
        }
        if args and isinstance(args[0], str):
            fields["session_id"] = args[0]
        if exc.status_code >= 500:
            logger.error("业务处理失败", extra=fields, exc_info=exc)
        else:
            logger.warning("业务请求被拒绝", extra=fields)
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
        logger.warning("创建会话参数非法", extra={"error": "岗位名称不能为空"})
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

    setup_logging()
    uvicorn.run(
        "backend.main:app",
        host=config.app_host(),
        port=config.app_port(),
        reload=False,
        log_config=None,
    )
