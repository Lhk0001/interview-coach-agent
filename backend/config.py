"""集中配置：项目路径、数据目录、服务端口与大模型参数。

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
APP_VERSION = "0.1.0"

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8100

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
MOCK_MODEL = "mock-interviewer"


def load_env() -> None:
    """加载项目根目录下的 .env（不覆盖已有环境变量）。"""
    if load_dotenv is not None and ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)


def data_dir() -> Path:
    """SQLite 数据目录，可通过 DATA_DIR 覆盖（测试用临时目录隔离）。"""
    return Path(os.getenv("DATA_DIR") or (ROOT_DIR / "data"))


def db_path() -> Path:
    return data_dir() / "interview.db"


def app_host() -> str:
    return (os.getenv("APP_HOST") or DEFAULT_HOST).strip()


def app_port() -> int:
    try:
        return int(os.getenv("APP_PORT") or DEFAULT_PORT)
    except ValueError:
        return DEFAULT_PORT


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
