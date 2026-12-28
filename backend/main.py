"""FastAPI 服务入口：接口路由、静态资源托管、访问日志与启动。"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import mimetypes
import re
import time
from contextlib import asynccontextmanager
from typing import Annotated, Any, Callable, Dict, Optional, Tuple
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import auth, config, db, mcp_client, prompts, resumes, security, skills, store, tools
from .agent import AgentError, InterviewAgent
from .llm import build_llm
from .logging_config import (
    REQUEST_ID_HEADER,
    normalize_request_id,
    reset_request_id,
    set_request_id,
    setup_logging,
)
from .ratelimit import SlidingWindowLimiter
from .schemas import (
    AnswerIn,
    AuthIn,
    ChangePasswordIn,
    LlmConfigIn,
    ResumeRenameIn,
    SessionCreate,
    SessionRenameIn,
)

logger = logging.getLogger(__name__)

_SESSION_ID_PATTERN = re.compile(r"^/api/sessions/([^/]+)")
_BASE_URL_PATTERN = re.compile(r"^https?://[^\s/]+")

CurrentUser = Annotated[Dict[str, Any], Depends(auth.get_current_user)]
OptionalUser = Annotated[Optional[Dict[str, Any]], Depends(auth.get_optional_user)]


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    llm_public = config.llm_public_settings()
    logger.info(
        "应用启动",
        extra={
            "app": config.APP_NAME,
            "version": config.APP_VERSION,
            "log_level": config.log_level(),
            "log_format": config.log_format(),
            "llm_mode": llm_public["mode"],
            "model": llm_public["model"],
            "source": llm_public["source"],
            "api_key_masked": llm_public["api_key_masked"],
        },
    )
    try:
        store.init_db()
    except Exception:
        logger.critical("数据库初始化失败，服务无法启动", exc_info=True)
        raise
    try:
        problems = skills.validate()
    except skills.SkillConfigError:
        logger.critical("岗位技能包加载失败，服务无法启动", exc_info=True)
        raise
    if problems:
        logger.warning("岗位技能包配置存在问题", extra={"problems": "; ".join(problems)})
    try:
        yield
    finally:
        try:
            mcp_client.shutdown()
        except Exception:  # pragma: no cover - 关闭失败不影响退出
            logger.warning("关闭 MCP 会话失败", exc_info=True)
        tools.reset_cache()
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
    """绑定请求 ID 与请求级模型配置、统计耗时、记录访问日志，并兜底未捕获异常。"""
    request_id = normalize_request_id(request.headers.get(REQUEST_ID_HEADER))
    token = set_request_id(request_id)
    llm_token = config.set_request_llm_override(
        api_key=request.headers.get(config.LLM_API_KEY_HEADER, ""),
        base_url=request.headers.get(config.LLM_BASE_URL_HEADER, ""),
        model=request.headers.get(config.LLM_MODEL_HEADER, ""),
    )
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
        config.reset_request_llm_override(llm_token)
        reset_request_id(token)


_agent: Optional[InterviewAgent] = None


def get_agent() -> InterviewAgent:
    """惰性初始化全局 Agent 模板（始终使用环境变量 / .env 默认配置）。"""
    global _agent
    if _agent is None:
        store.init_db()
        token = config.set_request_llm_override()
        try:
            llm = build_llm()
            info = config.llm_public_settings()
        finally:
            config.reset_request_llm_override(token)
        _agent = InterviewAgent(llm)
        logger.info(
            "Agent 初始化完成",
            extra={
                "llm_mode": "mock" if llm.mock else "api",
                "model": llm.model,
                "source": info["source"],
                "api_key_masked": info["api_key_masked"],
                "database": db.safe_database_url(),
            },
        )
    return _agent


def get_request_agent(user_id: Optional[str] = None) -> InterviewAgent:
    """返回绑定当前请求模型配置的 Agent。

    请求头 Key 或当前登录用户的自定义 Key 生效时，基于全局模板浅拷贝并替换为该请求专属
    LLM 客户端；否则复用全局模板。不同用户 / 请求之间互不影响。
    """
    agent = get_agent()
    use_custom = config.has_request_llm_override() or (
        bool(user_id) and config.has_runtime_llm_config(user_id)
    )
    if not use_custom:
        return agent
    scoped = copy.copy(agent)
    scoped.llm = build_llm(user_id)
    return scoped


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
        if kwargs.get("user_id"):
            fields["user_id"] = kwargs["user_id"]
        if args and isinstance(args[0], str):
            fields["session_id"] = args[0]
        if exc.status_code >= 500:
            logger.error("业务处理失败", extra=fields, exc_info=exc)
        else:
            logger.warning("业务请求被拒绝", extra=fields)
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


# ------------------------------ 认证路由 ------------------------------

# 登录 / 注册按 IP 做内存限流（scrypt 是 CPU 密集操作，防止脚本打满 CPU）
_auth_limiter = SlidingWindowLimiter()


def _check_auth_rate_limit(request: Request) -> None:
    """同一 IP 超过每分钟上限时返回 429（AUTH_RATE_LIMIT_PER_MINUTE=0 可关闭）。"""
    limit = config.auth_rate_limit_per_minute()
    if limit <= 0:
        return
    client = request.client.host if request.client else "unknown"
    if not _auth_limiter.allow(f"auth:{client}", limit):
        raise HTTPException(status_code=429, detail="操作过于频繁，请稍后再试")


def _login_response(response: Response, user: Dict[str, Any]) -> None:
    token, _ = auth.issue_token(user["id"])
    auth.set_auth_cookie(response, token)


@app.post("/api/auth/register", status_code=201)
def register(payload: AuthIn, request: Request, response: Response) -> Dict[str, Any]:
    """注册新用户并自动登录（写入 HttpOnly Cookie）。"""
    _check_auth_rate_limit(request)
    try:
        username = security.validate_username(payload.username)
        password = security.validate_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        user = store.create_user(username, security.hash_password(password))
    except ValueError as exc:
        logger.warning("注册失败", extra={"username": username, "error": str(exc)})
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    store.delete_expired_tokens()
    _login_response(response, user)
    logger.info("用户注册并登录", extra={"user_id": user["id"], "username": user["username"]})
    return {"user": user}


@app.post("/api/auth/login")
def login(payload: AuthIn, request: Request, response: Response) -> Dict[str, Any]:
    _check_auth_rate_limit(request)
    username = (payload.username or "").strip()
    record = store.get_user_by_username(username)
    if not record or not security.verify_password(payload.password, record["password_hash"]):
        logger.warning("登录失败", extra={"username": username})
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    user = store.get_user(record["id"])
    if not user:  # pragma: no cover - 查询后立即被删除的极端情况
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    store.delete_expired_tokens()
    _login_response(response, user)
    logger.info("用户登录成功", extra={"user_id": user["id"], "username": user["username"]})
    return {"user": user}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> Dict[str, Any]:
    token = auth.extract_token(request)
    if token:
        store.delete_auth_token(security.hash_token(token))
    auth.clear_auth_cookie(response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: CurrentUser) -> Dict[str, Any]:
    return {"user": user}


@app.post("/api/auth/change-password")
def change_password(
    payload: ChangePasswordIn, request: Request, user: CurrentUser
) -> Dict[str, Any]:
    """修改当前登录用户的密码：验证旧密码后更新哈希，并撤销其他设备的登录令牌。"""
    record = store.get_user_by_username(user["username"])
    if not record or not security.verify_password(payload.old_password, record["password_hash"]):
        logger.warning("修改密码失败", extra={"user_id": user["id"], "error": "旧密码错误"})
        raise HTTPException(status_code=400, detail="旧密码不正确")
    try:
        new_password = security.validate_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if security.verify_password(new_password, record["password_hash"]):
        raise HTTPException(status_code=400, detail="新密码不能与旧密码相同")
    store.update_user_password(user["id"], security.hash_password(new_password))
    token = auth.extract_token(request)
    if token:
        store.delete_user_tokens(user["id"], keep_token_hash=security.hash_token(token))
    logger.info("密码修改成功", extra={"user_id": user["id"], "username": user["username"]})
    return {"ok": True}


@app.delete("/api/auth/account")
def delete_account(response: Response, user: CurrentUser) -> Dict[str, Any]:
    """注销当前账号：删除用户及全部数据、本地 Key 配置，并清除登录 Cookie。"""
    user_id = user["id"]
    username = user["username"]
    config.clear_runtime_llm_config(user_id)
    store.delete_user(user_id)
    resumes.remove_user_files(user_id)
    auth.clear_auth_cookie(response)
    logger.info("账号已注销", extra={"user_id": user_id, "username": username})
    return {"ok": True}


# ------------------------------ 接口路由 ------------------------------


@app.get("/api/health")
def health(user: OptionalUser) -> Dict[str, Any]:
    user_id = user["id"] if user else None
    settings = config.llm_public_settings(user_id)
    return {
        "status": "ok",
        "mode": settings["mode"],
        "model": settings["model"],
        "source": settings["source"],
        "version": config.APP_VERSION,
    }


@app.get("/api/llm/config")
def get_llm_config(user: CurrentUser) -> Dict[str, Any]:
    """查看当前登录用户的模型配置（Key 脱敏，不返回明文）。"""
    return config.llm_public_settings(user["id"])


@app.post("/api/llm/config")
def set_llm_config(payload: LlmConfigIn, user: CurrentUser) -> Dict[str, Any]:
    """为当前登录用户保存自定义 API Key / Base URL / 模型（按用户隔离持久化）。"""
    user_id = user["id"]
    api_key = payload.api_key.strip()
    if not api_key and not config.has_runtime_llm_config(user_id):
        logger.warning("设置自定义模型配置失败", extra={"user_id": user_id, "error": "未提供 API Key"})
        raise HTTPException(status_code=400, detail="请填写 API Key")
    if api_key and (config.is_placeholder_key(api_key) or len(api_key) < 8):
        logger.warning("设置自定义模型配置失败", extra={"user_id": user_id, "error": "API Key 无效"})
        raise HTTPException(status_code=400, detail="API Key 无效，请填写真实可用的 Key")
    base_url = payload.base_url.strip()
    if base_url and not _BASE_URL_PATTERN.match(base_url):
        logger.warning(
            "设置自定义模型配置失败", extra={"user_id": user_id, "error": "Base URL 非法"}
        )
        raise HTTPException(status_code=400, detail="Base URL 需以 http:// 或 https:// 开头")
    try:
        config.set_runtime_llm_config(
            user_id, api_key=api_key, base_url=base_url, model=payload.model.strip()
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    settings = config.llm_public_settings(user_id)
    logger.info(
        "已应用自定义模型配置",
        extra={
            "user_id": user_id,
            "llm_mode": settings["mode"],
            "model": settings["model"],
            "base_url": settings["base_url"],
            "source": settings["source"],
            "api_key_masked": settings["api_key_masked"],
            "persisted": settings["persisted"],
        },
    )
    return settings


@app.delete("/api/llm/config")
def clear_llm_config(user: CurrentUser) -> Dict[str, Any]:
    """清除当前登录用户的自定义配置，恢复环境变量 / .env 默认配置。"""
    user_id = user["id"]
    config.clear_runtime_llm_config(user_id)
    settings = config.llm_public_settings(user_id)
    logger.info(
        "已清除自定义模型配置，恢复默认配置",
        extra={
            "user_id": user_id,
            "llm_mode": settings["mode"],
            "model": settings["model"],
            "source": settings["source"],
            "persisted": settings["persisted"],
        },
    )
    return settings


@app.get("/api/presets")
def presets(_: CurrentUser) -> Dict[str, Any]:
    focus_map = skills.role_focus_map()
    roles = [{**item, "focus": focus_map.get(item["role"], [])} for item in prompts.PRESETS]
    max_rounds = config.agent_tool_max_rounds()
    return {
        "roles": roles,
        "levels": prompts.LEVELS,
        "interview_types": prompts.INTERVIEW_TYPES,
        "difficulties": prompts.DIFFICULTIES,
        "dimensions": prompts.DIMENSIONS,
        "max_followups": prompts.MAX_FOLLOWUPS,
        "max_questions": {"min": 3, "max": 10, "default": 5},
        "interview_type_guides": skills.interview_type_guides(),
        "level_guides": skills.level_guides(),
        "tools": {
            "enabled": config.agent_tools_enabled() and max_rounds > 0,
            "max_rounds": max_rounds,
        },
    }


@app.post("/api/sessions", status_code=201)
def create_session(payload: SessionCreate, user: CurrentUser) -> Dict[str, Any]:
    role = payload.job_role.strip()
    if not role:
        logger.warning("创建会话参数非法", extra={"error": "岗位名称不能为空"})
        raise HTTPException(status_code=400, detail="岗位名称不能为空")
    data = payload.model_dump()
    data["job_role"] = role
    user_id = user["id"]
    resume_id = (payload.resume_id or "").strip()
    if resume_id:
        resume = store.get_resume(resume_id, user_id)
        if not resume or resume.get("kind") != "resume":
            raise HTTPException(status_code=404, detail="所选简历不存在或已被删除，请重新选择")
        version = int(payload.resume_version or resume["current_version"])
        version_row = store.get_resume_version(resume_id, user_id, version)
        if not version_row:
            raise HTTPException(status_code=404, detail="所选简历版本不存在，请重新选择版本")
        # 以简历该版本的提取文本作为本次面试的简历内容，并记录来源快照
        data["resume_text"] = (version_row["text_content"] or "")[:8000]
        data["resume_id"] = resume_id
        data["resume_version"] = version
        data["resume_name"] = version_row["filename"]
        logger.info(
            "创建会话引用已上传简历",
            extra={
                "user_id": user_id,
                "resume_id": resume_id,
                "resume_version": version,
                "resume_text_chars": len(data["resume_text"]),
            },
        )
    else:
        data["resume_id"] = ""
        data["resume_version"] = None
        data["resume_name"] = ""
    jd_id = (payload.jd_id or "").strip()
    if jd_id:
        jd = store.get_resume(jd_id, user_id)
        if not jd or jd.get("kind") != "jd":
            raise HTTPException(status_code=404, detail="所选 JD 不存在或已被删除，请重新选择")
        jd_version = int(payload.jd_version or jd["current_version"])
        jd_row = store.get_resume_version(jd_id, user_id, jd_version)
        if not jd_row:
            raise HTTPException(status_code=404, detail="所选 JD 版本不存在，请重新选择版本")
        # 以 JD 该版本的提取文本作为本次面试的岗位描述（会话 jd_text 上限 6000 字）
        data["jd_text"] = (jd_row["text_content"] or "")[:6000]
        data["jd_id"] = jd_id
        data["jd_version"] = jd_version
        data["jd_name"] = jd_row["filename"]
        logger.info(
            "创建会话引用已上传 JD",
            extra={
                "user_id": user_id,
                "jd_id": jd_id,
                "jd_version": jd_version,
                "jd_text_chars": len(data["jd_text"]),
            },
        )
    else:
        data["jd_id"] = ""
        data["jd_version"] = None
        data["jd_name"] = ""
    return _run(get_request_agent(user_id).create_session, data, user_id=user_id)


@app.get("/api/sessions")
def list_sessions(
    user: CurrentUser,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    q: str = Query(default="", max_length=64),
) -> Dict[str, Any]:
    items, total = store.list_sessions(user["id"], limit=limit, offset=offset, q=q)
    return {"sessions": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/sessions/{session_id}")
def session_detail(session_id: str, user: CurrentUser) -> Dict[str, Any]:
    detail = store.get_session_detail(session_id, user["id"])
    if not detail:
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    return detail


@app.delete("/api/sessions/{session_id}")
def delete_session(session_id: str, user: CurrentUser) -> Dict[str, Any]:
    if not store.delete_session(session_id, user["id"]):
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    return {"ok": True}


@app.patch("/api/sessions/{session_id}")
def rename_session(
    session_id: str, payload: SessionRenameIn, user: CurrentUser
) -> Dict[str, Any]:
    """重命名会话标题（仅本人会话可改）。"""
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="会话标题不能为空")
    updated = store.update_session(session_id, user["id"], title=title)
    if not updated:
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    return {"session": updated}


def _build_report_markdown(session: Dict[str, Any], report: Dict[str, Any]) -> str:
    """把复盘报告渲染为 Markdown 文本，用于导出下载。"""
    dims = report.get("dimensions") or {}
    strengths = report.get("strengths") or []
    weaknesses = report.get("weaknesses") or []
    suggestions = report.get("suggestions") or []
    summaries = report.get("question_summaries") or []

    lines = [
        "# 面试复盘报告",
        "",
        "> 岗位：{}　级别：{}　类型：{}　难度：{}".format(
            session.get("job_role", ""),
            session.get("level", ""),
            session.get("interview_type", ""),
            session.get("difficulty", ""),
        ),
        "> 题量：{} 题　生成时间：{}".format(
            session.get("max_questions", ""), report.get("created_at", "")
        ),
        "",
        "## 综合得分",
        "",
        f"**{report.get('overall_score', 0)} 分**",
        "",
        "## 总结",
        "",
        str(report.get("summary") or ""),
        "",
        "## 维度评分",
        "",
        "| 维度 | 均分 |",
        "| --- | ---: |",
    ]
    for name, score in dims.items():
        lines.append(f"| {name} | {score} |")

    lines += ["", "## 核心优势", ""]
    if strengths:
        lines.extend(f"- {item}" for item in strengths)
    else:
        lines.append("- 无")

    lines += ["", "## 主要不足", ""]
    if weaknesses:
        lines.extend(f"- {item}" for item in weaknesses)
    else:
        lines.append("- 无")

    lines += ["", "## 改进建议", ""]
    if suggestions:
        for index, item in enumerate(suggestions, 1):
            lines.append(f"{index}. {item}")
    else:
        lines.append("（暂无）")

    lines += ["", "## 逐题回顾", ""]
    if summaries:
        for item in summaries:
            lines.append(f"### 第 {item.get('index', '')} 题：{item.get('question', '')}")
            lines.append("")
            lines.append(f"- 得分：{item.get('score', 0)}")
            lines.append(f"- 点评：{item.get('comment', '')}")
            lines.append("")
    else:
        lines.append("（暂无逐题记录）")
    return "\n".join(lines)


@app.get("/api/sessions/{session_id}/report/export")
def export_report(session_id: str, user: CurrentUser) -> Response:
    """导出复盘报告为 Markdown 文件（附件下载）。"""
    detail = store.get_session_detail(session_id, user["id"])
    if not detail:
        raise HTTPException(status_code=404, detail="会话不存在或已被删除")
    report = detail["report"]
    if not report:
        raise HTTPException(status_code=404, detail="该会话尚未生成复盘报告")
    markdown = _build_report_markdown(detail["session"], report)
    filename = f"interview-report-{session_id}.md"
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/sessions/{session_id}/answer")
def answer(session_id: str, payload: AnswerIn, user: CurrentUser) -> Dict[str, Any]:
    user_id = user["id"]
    return _run(
        get_request_agent(user_id).answer,
        session_id,
        payload.content,
        user_id=user_id,
    )


@app.post("/api/sessions/{session_id}/answer/stream")
async def answer_stream(
    session_id: str, payload: AnswerIn, user: CurrentUser
) -> StreamingResponse:
    """流式回答：SSE 依次返回 evaluation（评估）→ delta（打字机分片）→ done（最终详情）。

    agent.stream_answer 是同步生成器，内部含两次同步大模型调用（评估 / 出题，各数秒）；
    每次取下一个事件都交给线程池执行，避免阻塞事件循环导致其他请求被卡住。
    """
    user_id = user["id"]
    agent = get_request_agent(user_id)

    async def event_generator():
        events = agent.stream_answer(session_id, payload.content, user_id)
        try:
            while True:
                event = await run_in_threadpool(next, events, None)
                if event is None:
                    break
                if event["type"] == "delta":
                    await asyncio.sleep(0.02)
                yield (
                    f"event: {event['type']}\n"
                    f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                )
        except AgentError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)}, ensure_ascii=False)}\n\n"
        finally:
            try:
                await run_in_threadpool(events.close)
            except Exception:  # pragma: no cover - 生成器已结束或已关闭
                pass

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/sessions/{session_id}/hint")
def hint(session_id: str, user: CurrentUser) -> Dict[str, Any]:
    user_id = user["id"]
    return _run(get_request_agent(user_id).hint, session_id, user_id=user_id)


@app.post("/api/sessions/{session_id}/skip")
def skip(session_id: str, user: CurrentUser) -> Dict[str, Any]:
    user_id = user["id"]
    return _run(get_request_agent(user_id).skip_question, session_id, user_id=user_id)


@app.post("/api/sessions/{session_id}/finish")
def finish(session_id: str, user: CurrentUser) -> Dict[str, Any]:
    user_id = user["id"]
    return _run(get_request_agent(user_id).finish, session_id, user_id=user_id)


# ------------------------------ 简历 / JD 文件库 ------------------------------


def _format_size_limit(limit: int) -> str:
    if limit >= 1024 * 1024:
        return f"{limit / (1024 * 1024):g} MB"
    return f"{max(1, limit // 1024)} KB"


async def _prepare_resume_upload(
    file: UploadFile, label: str = "简历"
) -> Tuple[str, bytes, str, str, bool, str]:
    """校验扩展名与大小、读取上传内容，并在线程池做文本提取。

    返回 ``(规范化文件名, 原始字节, 扩展名, 提取文本, 是否截断, sha256)``；
    校验 / 解析失败抛 400，读取大小超限同样拒绝。
    """
    filename = resumes.normalize_filename(file.filename or "")
    try:
        resumes.resolve_ext(filename)
    except resumes.ResumeError as exc:
        await file.close()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    limit = config.max_resume_bytes()
    chunks = bytearray()
    try:
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            chunks.extend(chunk)
            if len(chunks) > limit:
                raise HTTPException(
                    status_code=400,
                    detail=f"{label}文件不能超过 {_format_size_limit(limit)}",
                )
    finally:
        await file.close()
    data = bytes(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="文件内容为空，请重新选择文件")
    try:
        text, ext, truncated = await run_in_threadpool(resumes.extract_text, filename, data)
    except resumes.ResumeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sha256 = hashlib.sha256(data).hexdigest()
    return filename, data, ext, text, truncated, sha256


def _parse_kind(kind: str) -> str:
    """校验资料类型（resume / jd），非法值返回 400。"""
    try:
        return resumes.validate_kind(kind)
    except resumes.ResumeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/resumes")
def list_resumes(
    user: CurrentUser, kind: str = Query(default="resume", max_length=16)
) -> Dict[str, Any]:
    """当前用户指定类型（resume 简历 / jd 岗位描述）的已上传文档列表。"""
    kind = _parse_kind(kind)
    return {
        "kind": kind,
        "resumes": store.list_resumes(user["id"], kind),
        "limits": {
            "max_bytes": config.max_resume_bytes(),
            "max_resumes": config.max_resumes_per_user(),
            "max_versions": config.max_resume_versions(),
            "max_text_chars": resumes.MAX_TEXT_CHARS,
            "extensions": list(resumes.ALLOWED_EXTENSIONS),
        },
    }


@app.post("/api/resumes", status_code=201)
async def upload_resume(
    user: CurrentUser,
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form()] = "",
    kind: Annotated[str, Form()] = "resume",
) -> Dict[str, Any]:
    """上传简历或 JD 文件：保留源文件 + 提取文本，作为新文档的第 1 版。"""
    user_id = user["id"]
    kind = _parse_kind(kind)
    label = resumes.kind_label(kind)
    filename, data, ext, text, truncated, sha256 = await _prepare_resume_upload(file, label)
    resume_id = uuid4().hex[:12]
    stored_path = resumes.build_stored_path(user_id, resume_id, 1, ext, sha256)
    try:
        await run_in_threadpool(resumes.write_original, stored_path, data)
    except resumes.ResumeError as exc:
        logger.error(
            f"{label}源文件保存失败",
            extra={"user_id": user_id, "resume_id": resume_id, "kind": kind, "error": str(exc)},
        )
        raise HTTPException(status_code=500, detail="文件保存失败，请稍后重试") from exc
    display_name = (name or "").strip() or filename.rsplit(".", 1)[0] or filename
    try:
        detail = await run_in_threadpool(
            lambda: store.create_resume(
                user_id,
                display_name[:120],
                kind=kind,
                resume_id=resume_id,
                filename=filename,
                ext=ext,
                mime_type=resumes.mime_for(ext),
                size_bytes=len(data),
                sha256=sha256,
                stored_path=stored_path,
                text_content=text,
                truncated=truncated,
            )
        )
    except ValueError as exc:
        resumes.remove_resume_files(user_id, resume_id)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        resumes.remove_resume_files(user_id, resume_id)
        logger.exception(
            f"{label}入库失败",
            extra={"user_id": user_id, "resume_id": resume_id, "kind": kind},
        )
        raise HTTPException(status_code=500, detail="文件保存失败，请稍后重试") from None
    logger.info(
        f"{label}已上传",
        extra={
            "user_id": user_id,
            "resume_id": resume_id,
            "kind": kind,
            "ext": ext,
            "size_bytes": len(data),
            "text_chars": len(text),
            "truncated": truncated,
        },
    )
    return {"resume": detail}


@app.get("/api/resumes/{resume_id}")
def resume_detail(resume_id: str, user: CurrentUser) -> Dict[str, Any]:
    """简历详情：全部版本元数据 + 当前版本提取文本。"""
    detail = store.get_resume(resume_id, user["id"])
    if not detail:
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    return {"resume": detail}


@app.patch("/api/resumes/{resume_id}")
def rename_resume(
    resume_id: str, payload: ResumeRenameIn, user: CurrentUser
) -> Dict[str, Any]:
    """重命名简历。"""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="简历名称不能为空")
    detail = store.rename_resume(resume_id, user["id"], name)
    if not detail:
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    return {"resume": detail}


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: str, user: CurrentUser) -> Dict[str, Any]:
    """删除简历及其全部版本源文件（已创建的历史面试不受影响）。"""
    user_id = user["id"]
    if not store.delete_resume(resume_id, user_id):
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    resumes.remove_resume_files(user_id, resume_id)
    logger.info("简历已删除", extra={"user_id": user_id, "resume_id": resume_id})
    return {"ok": True}


@app.post("/api/resumes/{resume_id}/versions", status_code=201)
async def upload_resume_version(
    resume_id: str, user: CurrentUser, file: Annotated[UploadFile, File()]
) -> Dict[str, Any]:
    """为已有简历上传新版本（保留旧版本源文件，新版本自动设为当前版本）。"""
    user_id = user["id"]
    current = await run_in_threadpool(store.get_resume, resume_id, user_id)
    if not current:
        await file.close()
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    label = resumes.kind_label(current.get("kind", "resume"))
    limit = config.max_resume_versions()
    if int(current["version_count"]) >= limit:
        await file.close()
        raise HTTPException(
            status_code=400,
            detail=f"该{label}最多保留 {limit} 个版本，如需继续更新请删除重建",
        )
    version = int(current["latest_version"]) + 1
    filename, data, ext, text, truncated, sha256 = await _prepare_resume_upload(file, label)
    latest = current.get("latest") or {}
    if latest.get("sha256") == sha256:
        raise HTTPException(status_code=400, detail="新版本与最新版本内容相同，无需重复上传")
    stored_path = resumes.build_stored_path(user_id, resume_id, version, ext, sha256)
    try:
        await run_in_threadpool(resumes.write_original, stored_path, data)
    except resumes.ResumeError as exc:
        logger.error(
            f"{label}新版本源文件保存失败",
            extra={"user_id": user_id, "resume_id": resume_id, "error": str(exc)},
        )
        raise HTTPException(status_code=500, detail="文件保存失败，请稍后重试") from exc
    try:
        detail = await run_in_threadpool(
            lambda: store.add_resume_version(
                resume_id,
                user_id,
                version=version,
                filename=filename,
                ext=ext,
                mime_type=resumes.mime_for(ext),
                size_bytes=len(data),
                sha256=sha256,
                stored_path=stored_path,
                text_content=text,
                truncated=truncated,
            )
        )
    except ValueError as exc:
        await run_in_threadpool(resumes.remove_stored_file, stored_path)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        await run_in_threadpool(resumes.remove_stored_file, stored_path)
        logger.exception(
            f"{label}新版本入库失败",
            extra={"user_id": user_id, "resume_id": resume_id, "version": version},
        )
        raise HTTPException(status_code=409, detail="版本已更新，请刷新后重试") from None
    if not detail:
        await run_in_threadpool(resumes.remove_stored_file, stored_path)
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    logger.info(
        f"{label}新版本已上传",
        extra={
            "user_id": user_id,
            "resume_id": resume_id,
            "version": version,
            "ext": ext,
            "size_bytes": len(data),
            "text_chars": len(text),
            "truncated": truncated,
        },
    )
    return {"resume": detail}


@app.post("/api/resumes/{resume_id}/versions/{version}/current")
def set_resume_current(resume_id: str, version: int, user: CurrentUser) -> Dict[str, Any]:
    """把简历的某个历史版本设为当前版本（后续新建面试默认使用它）。"""
    try:
        detail = store.set_resume_current_version(resume_id, user["id"], version)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not detail:
        raise HTTPException(status_code=404, detail="简历不存在或已被删除")
    logger.info(
        "已切换简历当前版本",
        extra={"user_id": user["id"], "resume_id": resume_id, "version": version},
    )
    return {"resume": detail}


@app.get("/api/resumes/{resume_id}/versions/{version}")
def resume_version_detail(resume_id: str, version: int, user: CurrentUser) -> Dict[str, Any]:
    """简历指定版本详情（含该版本提取文本，供新建面试时预览所选版本内容）。"""
    item = store.get_resume_version(resume_id, user["id"], version)
    if not item:
        raise HTTPException(status_code=404, detail="简历或版本不存在")
    data = {key: value for key, value in item.items() if key != "stored_path"}
    return {"version": data}


@app.get("/api/resumes/{resume_id}/versions/{version}/download")
def download_resume(resume_id: str, version: int, user: CurrentUser) -> FileResponse:
    """下载简历某个版本的原始源文件（保留上传时的文件名）。"""
    item = store.get_resume_version(resume_id, user["id"], version)
    if not item:
        raise HTTPException(status_code=404, detail="简历或版本不存在")
    path = resumes.original_file(item["stored_path"])
    if path is None:
        raise HTTPException(status_code=404, detail="简历源文件不存在，可能已被清理")
    return FileResponse(
        path,
        media_type=item["mime_type"],
        filename=item["filename"],
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


# ------------------------------ 静态资源 ------------------------------

# Windows 注册表可能把 .js 映射成 text/plain，导致浏览器拒绝执行 ES Module；
# 显式注册前端静态资源的 MIME 类型，保证 uvicorn 直接托管 frontend/dist 时行为一致。
for _ext, _mime in (
    (".js", "text/javascript"),
    (".mjs", "text/javascript"),
    (".css", "text/css"),
    (".svg", "image/svg+xml"),
    (".json", "application/json"),
    (".woff2", "font/woff2"),
):
    mimetypes.add_type(_mime, _ext)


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
