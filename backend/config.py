"""集中配置：项目路径、数据库、服务端口与大模型参数。

配置来源优先级：环境变量 > 项目根目录 .env > 代码默认值。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

APP_NAME = "面试陪练 Agent"
APP_VERSION = "0.4.0"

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


def llm_settings() -> Dict[str, object]:
    """读取大模型配置。未配置有效 Key（或 LLM_MODE=mock）时返回 mock 模式。"""
    load_env()
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).strip()
    model = (os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip()
    mode = (os.getenv("LLM_MODE") or "auto").strip().lower()
    force_mock = (
        mode == "mock"
        or not api_key
        or api_key.startswith("sk-xxx")
        or api_key.startswith("your-")
    )
    return {
        "mock": force_mock,
        "api_key": "" if force_mock else api_key,
        "base_url": base_url,
        "model": MOCK_MODEL if force_mock else model,
    }
