"""集中配置：项目路径、数据库、服务端口、大模型参数与日志参数。

大模型配置优先级：
请求级请求头（request，按请求隔离）
> 登录用户自定义配置（runtime，按用户 id 持久化到本地文件）
> 环境变量 > 项目根目录 .env > 代码默认值。
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from contextvars import ContextVar, Token
from pathlib import Path
from typing import Any, Dict, Optional, Set

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

logger = logging.getLogger(__name__)

APP_NAME = "面试陪练 Agent"
APP_VERSION = "0.7.0"

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8100

# 默认连接 docker-compose 起的 MySQL（宿主机 3307 -> 容器 3306）
DEFAULT_DATABASE_URL = (
    "mysql+pymysql://interview:interview@127.0.0.1:3307/interview_coach?charset=utf8mb4"
)

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
MOCK_MODEL = "mock-interviewer"
PLACEHOLDER_KEY_PREFIXES = ("sk-xxx", "your-")
DEFAULT_LLM_CONFIG_DIR = str(ROOT_DIR / "data" / "users")
DEFAULT_RESUME_DIR = str(ROOT_DIR / "data" / "resumes")
DEFAULT_MAX_RESUME_BYTES = 5 * 1024 * 1024
DEFAULT_MAX_RESUMES_PER_USER = 10
DEFAULT_MAX_RESUME_VERSIONS = 10
DEFAULT_AGENT_TOOLS_ENABLED = True
DEFAULT_AGENT_TOOL_MAX_ROUNDS = 2
DEFAULT_MCP_TIMEOUT_SECONDS = 15
_BASE_URL_PATTERN = re.compile(r"^https?://[^\s/]+")
_USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# 请求级自定义模型配置请求头：用于 API 客户端自带 Key（仅当次请求生效，服务端不保存）
LLM_API_KEY_HEADER = "X-LLM-API-Key"
LLM_BASE_URL_HEADER = "X-LLM-Base-URL"
LLM_MODEL_HEADER = "X-LLM-Model"
_request_llm_override: ContextVar[Optional[Dict[str, str]]] = ContextVar(
    "request_llm_override", default=None
)

# 登录用户自定义模型配置：内存缓存 + 每用户一个本地 JSON 文件（权限 0600，不写日志明文）
_user_llm_cache: Dict[str, Dict[str, str]] = {}
_user_llm_loaded: Set[str] = set()
# 多 worker 共享同一份配置目录时，用文件 (mtime_ns, size) 判断缓存是否过期
_user_llm_stamp: Dict[str, Optional[tuple]] = {}
_runtime_llm_lock = threading.Lock()

DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_LOG_FORMAT = "text"
DEFAULT_LOG_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_LOG_BACKUP_COUNT = 5
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LOG_FORMATS = ("text", "json")


def load_env() -> None:
    """加载项目根目录下的 .env（不覆盖已有环境变量）。"""
    if load_dotenv is not None and ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)


def database_url() -> str:
    """MySQL 连接串（SQLAlchemy URL）。未配置 DATABASE_URL 时使用本地默认值。"""
    load_env()
    return (os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL).strip()


def app_host() -> str:
    return (os.getenv("APP_HOST") or DEFAULT_HOST).strip()


def app_port() -> int:
    try:
        return int(os.getenv("APP_PORT") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


def cookie_secure() -> bool:
    """登录 Cookie 是否仅通过 HTTPS 发送（生产 HTTPS 部署时设为 true）。"""
    load_env()
    return (os.getenv("COOKIE_SECURE") or "").strip().lower() in ("1", "true", "yes", "on")


def log_level() -> str:
    """日志级别（DEBUG / INFO / WARNING / ERROR / CRITICAL），非法值回退 INFO。"""
    load_env()
    value = (os.getenv("LOG_LEVEL") or DEFAULT_LOG_LEVEL).strip().upper()
    return value if value in _LOG_LEVELS else DEFAULT_LOG_LEVEL


def log_format() -> str:
    """日志格式：text（默认，便于本地阅读）或 json（便于日志采集）。"""
    load_env()
    value = (os.getenv("LOG_FORMAT") or DEFAULT_LOG_FORMAT).strip().lower()
    return value if value in _LOG_FORMATS else DEFAULT_LOG_FORMAT


def log_file() -> str:
    """日志文件路径；显式设置 LOG_FILE 为空串时关闭文件输出，仅打印到控制台。"""
    load_env()
    raw = os.getenv("LOG_FILE")
    if raw is None:
        return str(ROOT_DIR / "logs" / "app.log")
    return raw.strip()


def _int_env(name: str, default: int, minimum: int) -> int:
    try:
        value = int(os.getenv(name) or default)
    except ValueError:
        return default
    return value if value >= minimum else default


def log_max_bytes() -> int:
    load_env()
    return _int_env("LOG_MAX_BYTES", DEFAULT_LOG_MAX_BYTES, 1024)


def log_backup_count() -> int:
    load_env()
    return _int_env("LOG_BACKUP_COUNT", DEFAULT_LOG_BACKUP_COUNT, 0)


def db_pool_size() -> int:
    """数据库连接池常驻连接数（DATABASE_POOL_SIZE，默认 10）。"""
    load_env()
    return _int_env("DATABASE_POOL_SIZE", 10, 1)


def db_max_overflow() -> int:
    """连接池突发连接数（DATABASE_MAX_OVERFLOW，默认 20）。"""
    load_env()
    return _int_env("DATABASE_MAX_OVERFLOW", 20, 0)


def auth_rate_limit_per_minute() -> int:
    """登录 / 注册每 IP 每分钟允许的请求数（AUTH_RATE_LIMIT_PER_MINUTE，默认 10；0 关闭）。"""
    load_env()
    return _int_env("AUTH_RATE_LIMIT_PER_MINUTE", 10, 0)


def resume_dir() -> str:
    """简历 / JD 源文件存储目录（RESUME_DIR；默认 data/resumes，生产挂载在 app-data 卷内）。"""
    load_env()
    raw = os.getenv("RESUME_DIR")
    if raw is None:
        return DEFAULT_RESUME_DIR
    return raw.strip()


def max_resume_bytes() -> int:
    """单个上传文件（简历 / JD）大小上限（字节），默认 5 MB。"""
    load_env()
    return _int_env("MAX_RESUME_BYTES", DEFAULT_MAX_RESUME_BYTES, 1024)


def max_resumes_per_user() -> int:
    """每个用户最多保留的简历份数 / JD 份数（按类型分别计数），默认各 10。"""
    load_env()
    return _int_env("MAX_RESUMES_PER_USER", DEFAULT_MAX_RESUMES_PER_USER, 1)


def max_resume_versions() -> int:
    """每份简历 / JD 最多保留的历史版本数，默认 10。"""
    load_env()
    return _int_env("MAX_RESUME_VERSIONS", DEFAULT_MAX_RESUME_VERSIONS, 1)


def _bool_env(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


def agent_tools_enabled() -> bool:
    """真实模型是否启用题库 MCP 工具调用（AGENT_TOOLS_ENABLED，默认开启）。"""
    load_env()
    return _bool_env("AGENT_TOOLS_ENABLED", DEFAULT_AGENT_TOOLS_ENABLED)


def agent_tool_max_rounds() -> int:
    """单次出题最多允许的 tool-calling 轮数（AGENT_TOOL_MAX_ROUNDS，默认 2，0 关闭工具）。"""
    load_env()
    return min(5, _int_env("AGENT_TOOL_MAX_ROUNDS", DEFAULT_AGENT_TOOL_MAX_ROUNDS, 0))


def mcp_timeout_seconds() -> int:
    """MCP 服务启动与单次工具调用超时（MCP_TIMEOUT_SECONDS，默认 15 秒）。"""
    load_env()
    return _int_env("MCP_TIMEOUT_SECONDS", DEFAULT_MCP_TIMEOUT_SECONDS, 1)


# ------------------------------ API Key 脱敏 ------------------------------


def is_placeholder_key(api_key: str) -> bool:
    """判断 API Key 是否为空或仍为示例占位符。"""
    key = (api_key or "").strip().lower()
    return not key or key.startswith(PLACEHOLDER_KEY_PREFIXES)


def mask_api_key(api_key: str) -> str:
    """脱敏展示 API Key（仅保留首 3 位与末 4 位），用于接口返回与日志。"""
    key = (api_key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:3]}****{key[-4:]}"


# ------------------------------ 每用户自定义 Key 存储 ------------------------------


def llm_config_dir() -> str:
    """每用户自定义配置的存储目录；环境变量 LLM_CONFIG_DIR 为空串时仅存内存、不落盘。"""
    load_env()
    raw = os.getenv("LLM_CONFIG_DIR")
    if raw is None:
        return DEFAULT_LLM_CONFIG_DIR
    return raw.strip()


def _user_llm_path(user_id: str) -> Optional[Path]:
    if not user_id or not _USER_ID_PATTERN.match(user_id):
        return None
    dir_value = llm_config_dir()
    if not dir_value:
        return None
    return Path(dir_value) / f"{user_id}.json"


def _read_user_llm_file(user_id: str) -> Optional[Dict[str, str]]:
    path = _user_llm_path(user_id)
    if path is None or not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning(
            "用户模型配置文件无法读取，已忽略",
            extra={"user_id": user_id, "file": str(path), "error": f"{type(exc).__name__}: {exc}"},
        )
        return None
    if not isinstance(raw, dict):
        logger.warning("用户模型配置文件格式错误，已忽略", extra={"user_id": user_id, "file": str(path)})
        return None
    api_key = str(raw.get("api_key") or "").strip()
    if is_placeholder_key(api_key):
        logger.warning("用户模型配置文件缺少有效 API Key，已忽略", extra={"user_id": user_id})
        return None
    base_url = str(raw.get("base_url") or DEFAULT_BASE_URL).strip()
    model = str(raw.get("model") or DEFAULT_MODEL).strip()
    return {"api_key": api_key, "base_url": base_url, "model": model}


def _user_llm_file_stamp(user_id: str) -> Optional[tuple]:
    """用户配置文件当前指纹 (mtime_ns, size)；不存在或无持久化目录时为 None。"""
    path = _user_llm_path(user_id)
    if path is None:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _load_user_llm(user_id: str) -> Optional[Dict[str, str]]:
    stamp = _user_llm_file_stamp(user_id)
    with _runtime_llm_lock:
        if user_id in _user_llm_loaded and _user_llm_stamp.get(user_id) == stamp:
            cached = _user_llm_cache.get(user_id)
            return dict(cached) if cached else None
    record = _read_user_llm_file(user_id)
    with _runtime_llm_lock:
        _user_llm_loaded.add(user_id)
        _user_llm_stamp[user_id] = stamp
        if record:
            _user_llm_cache[user_id] = record
        else:
            _user_llm_cache.pop(user_id, None)
    return dict(record) if record else None


def _persist_user_llm(user_id: str, data: Optional[Dict[str, str]]) -> bool:
    """把某用户的配置原子写入本地文件（data 为 None 时删除）；失败仅告警不抛异常。"""
    path = _user_llm_path(user_id)
    if path is None:
        return False
    try:
        if data is None:
            if path.exists():
                path.unlink()
            return True
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".llm_user.", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError as exc:
        logger.warning(
            "用户模型配置无法写入本地文件，仅内存生效",
            extra={"user_id": user_id, "file": str(path), "error": f"{type(exc).__name__}: {exc}"},
        )
        return False


def set_runtime_llm_config(
    user_id: str, api_key: str = "", base_url: str = "", model: str = ""
) -> Dict[str, Any]:
    """保存某登录用户的自定义模型配置并持久化到 ``data/users/<user_id>.json``。

    ``api_key`` 留空且该用户已有配置时沿用原 Key，仅更新 Base URL / 模型；
    ``base_url`` / ``model`` 留空时取默认值或已有值。
    """
    existing = _load_user_llm(user_id) or {}
    with _runtime_llm_lock:
        cached = _user_llm_cache.get(user_id) or existing
        key = (api_key or "").strip() or str(cached.get("api_key", ""))
        if not key:
            raise ValueError("请填写 API Key")
        base = (base_url or "").strip() or str(cached.get("base_url", "")) or DEFAULT_BASE_URL
        name = (model or "").strip() or str(cached.get("model", "")) or DEFAULT_MODEL
        record = {"api_key": key, "base_url": base, "model": name}
        _user_llm_cache[user_id] = record
        _user_llm_loaded.add(user_id)
    _persist_user_llm(user_id, record)
    with _runtime_llm_lock:
        _user_llm_stamp[user_id] = _user_llm_file_stamp(user_id)
    return llm_public_settings(user_id)


def clear_runtime_llm_config(user_id: str) -> None:
    """清除某用户的自定义模型配置（内存 + 本地文件），恢复环境变量 / .env 默认配置。"""
    with _runtime_llm_lock:
        _user_llm_cache.pop(user_id, None)
        _user_llm_loaded.add(user_id)
    _persist_user_llm(user_id, None)
    with _runtime_llm_lock:
        _user_llm_stamp[user_id] = _user_llm_file_stamp(user_id)


def load_runtime_llm_config(user_id: str) -> bool:
    """从本地文件加载某用户的自定义配置；文件缺失/损坏时告警忽略（不打印 Key）。"""
    return _load_user_llm(user_id) is not None


def has_runtime_llm_config(user_id: Optional[str]) -> bool:
    return bool(user_id) and _load_user_llm(str(user_id)) is not None


def reset_runtime_llm_cache() -> None:
    """清空用户模型配置的内存缓存（服务重启/测试隔离时调用，不改动磁盘文件）。"""
    with _runtime_llm_lock:
        _user_llm_cache.clear()
        _user_llm_loaded.clear()
        _user_llm_stamp.clear()


# ------------------------------ 请求级 Key（ContextVar） ------------------------------


def _clean_base_url(value: str) -> str:
    candidate = (value or "").strip()[:300]
    return candidate if _BASE_URL_PATTERN.match(candidate) else ""


def set_request_llm_override(api_key: str = "", base_url: str = "", model: str = "") -> Token:
    """从请求头写入请求级模型配置（ContextVar）；Key 无效或缺失时清空为 None。

    请求级配置只存在于当前请求上下文，不落盘、不写日志、不影响其他请求。
    """
    key = (api_key or "").strip()[:300]
    if not key or is_placeholder_key(key) or len(key) < 8:
        return _request_llm_override.set(None)
    record = {
        "api_key": key,
        "base_url": _clean_base_url(base_url),
        "model": (model or "").strip()[:120],
    }
    return _request_llm_override.set(record)


def reset_request_llm_override(token: Token) -> None:
    _request_llm_override.reset(token)


def has_request_llm_override() -> bool:
    return _request_llm_override.get() is not None


# ------------------------------ 解析与公开信息 ------------------------------


def _resolve_llm(
    api_key: str, base_url: str, model: str, mode: str, active_source: str
) -> Dict[str, object]:
    force_mock = mode == "mock" or is_placeholder_key(api_key)
    return {
        "mock": force_mock,
        "api_key": "" if force_mock else api_key,
        "base_url": base_url,
        "model": MOCK_MODEL if force_mock else model,
        "source": "mock" if force_mock else active_source,
    }


def llm_settings(user_id: Optional[str] = None) -> Dict[str, object]:
    """读取当前生效的大模型配置。

    优先级：请求级请求头 > 当前登录用户自定义配置 > 环境变量 / .env > 默认值；
    未配置有效 Key 时返回 mock 模式。
    """
    load_env()
    request_override = _request_llm_override.get()
    if request_override is not None:
        api_key = str(request_override.get("api_key", "")).strip()
        base_url = (
            str(request_override.get("base_url", "")).strip()
            or (os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).strip()
        )
        model = (
            str(request_override.get("model", "")).strip()
            or (os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip()
        )
        return _resolve_llm(api_key, base_url, model, "auto", "request")

    if user_id:
        override = _load_user_llm(str(user_id))
        if override is not None:
            api_key = str(override.get("api_key", "")).strip()
            base_url = str(override.get("base_url") or DEFAULT_BASE_URL).strip()
            model = str(override.get("model") or DEFAULT_MODEL).strip()
            return _resolve_llm(api_key, base_url, model, "auto", "runtime")

    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).strip()
    model = (os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip()
    mode = (os.getenv("LLM_MODE") or "auto").strip().lower()
    return _resolve_llm(api_key, base_url, model, mode, "env")


def llm_source(user_id: Optional[str] = None) -> str:
    """当前模型配置来源：request（请求头）、runtime（用户自定义）、env 或 mock。"""
    return str(llm_settings(user_id)["source"])


def _user_llm_persisted(user_id: Optional[str]) -> bool:
    if not user_id:
        return False
    path = _user_llm_path(str(user_id))
    return bool(path and path.is_file())


def llm_public_settings(user_id: Optional[str] = None) -> Dict[str, Any]:
    """可公开返回的模型配置（不含明文 Key）。"""
    settings = llm_settings(user_id)
    api_key = str(settings["api_key"])
    mock = bool(settings["mock"])
    source = str(settings["source"])
    return {
        "mode": "mock" if mock else "api",
        "model": str(settings["model"]),
        "base_url": str(settings["base_url"]),
        "source": source,
        "has_api_key": bool(api_key),
        "api_key_masked": mask_api_key(api_key),
        "persisted": source == "env" or (source == "runtime" and _user_llm_persisted(user_id)),
        # request 级配置由调用方随请求携带，服务端不持久化
    }
