"""集中式日志系统：结构化输出、请求链路追踪、访问日志与轮转文件。

配置项（环境变量优先，其次项目根目录 .env，最后代码默认值）：
- LOG_LEVEL：DEBUG / INFO / WARNING / ERROR / CRITICAL，默认 INFO
- LOG_FORMAT：text（默认，便于本地阅读）或 json（便于日志采集）
- LOG_FILE：日志文件路径，默认 <项目根>/logs/app.log；设为空串关闭文件输出
- LOG_MAX_BYTES：单个日志文件轮转阈值，默认 10MB
- LOG_BACKUP_COUNT：轮转保留份数，默认 5

设计要点：
- 每条日志自动带上请求 ID（X-Request-ID），由 HTTP 中间件写入并在响应头回传；
- 业务日志通过 ``extra={"key": value}`` 附带结构化字段，文本格式追加在行尾，JSON 格式展开为字段；
- 不记录提示词正文、候选人回答正文与 API Key，避免敏感信息落盘；
- httpx / httpcore / openai 固定为 WARNING 以上，防止 DEBUG 级别泄露请求头（含 Authorization）。
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import re
import sys
import uuid
from contextvars import ContextVar, Token
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from . import config

REQUEST_ID_HEADER = "X-Request-ID"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_request_id: ContextVar[str] = ContextVar("request_id", default="-")

_RESERVED_ATTRS = frozenset(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys()
) | {"message", "asctime", "request_id", "taskName", "color_message"}

_signature: Optional[tuple] = None


# ------------------------------ 请求追踪 ------------------------------


def new_request_id() -> str:
    """生成新的请求 ID（16 位十六进制）。"""
    return uuid.uuid4().hex[:16]


def normalize_request_id(value: Optional[str]) -> str:
    """沿用调用方传入的合法 X-Request-ID；缺失或格式非法时重新生成。"""
    candidate = (value or "").strip()
    if REQUEST_ID_PATTERN.match(candidate):
        return candidate
    return new_request_id()


def get_request_id() -> str:
    """读取当前上下文中的请求 ID（无请求上下文时为 ``-``）。"""
    return _request_id.get()


def set_request_id(value: str) -> Token:
    return _request_id.set(value)


def reset_request_id(token: Token) -> None:
    _request_id.reset(token)


class RequestIdFilter(logging.Filter):
    """为所有日志记录补齐 request_id 字段。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        return True


# ------------------------------ 格式化 ------------------------------


def _iso_time(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds")


def _record_extras(record: logging.LogRecord) -> Dict[str, Any]:
    return {key: value for key, value in record.__dict__.items() if key not in _RESERVED_ATTRS}


class JsonFormatter(logging.Formatter):
    """单行 JSON 日志，便于 ELK / Loki / 云日志采集。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "time": _iso_time(record),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        payload.update(_record_extras(record))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """单行文本日志，本地开发可读性优先；结构化字段以 ``key=value`` 追加。"""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S")
        line = (
            f"{timestamp},{int(record.msecs):03d} {record.levelname:<8} "
            f"[{getattr(record, 'request_id', '-')}] {record.name}: {record.getMessage()}"
        )
        extras = _record_extras(record)
        if extras:
            line += " | " + " ".join(f"{key}={value}" for key, value in extras.items())
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        if record.stack_info:
            line += "\n" + self.formatStack(record.stack_info)
        return line


def build_formatter() -> logging.Formatter:
    if config.log_format() == "json":
        return JsonFormatter()
    return TextFormatter()


# ------------------------------ 初始化 ------------------------------


def _attach_uvicorn_loggers() -> None:
    """让 uvicorn 的启动/异常日志走统一格式；访问日志由本系统中间件接管。"""
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(logging.NOTSET)
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    access.disabled = True


def _silence_noisy_loggers() -> None:
    """HTTP 客户端库在 DEBUG 下可能输出请求头（含 Authorization），统一压到 WARNING。"""
    for name in ("httpx", "httpx2", "httpcore", "httpcore2", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _remove_app_handlers(root: logging.Logger) -> None:
    for handler in list(root.handlers):
        if getattr(handler, "_app_handler", False):
            root.removeHandler(handler)
            handler.close()


class _DynamicStdout:
    """始终写入当前 sys.stdout（兼容 pytest 捕获流切换/关闭，避免绑定过期流）。"""

    def write(self, message: str) -> int:
        stream = sys.stdout
        if stream is None or getattr(stream, "closed", False):
            return len(message)
        return stream.write(message)

    def flush(self) -> None:
        stream = sys.stdout
        if stream is None or getattr(stream, "closed", False):
            return
        stream.flush()


def setup_logging(*, force: bool = False) -> None:
    """初始化根日志器（幂等：配置未变化时直接返回；配置变化或 force=True 时重建处理器）。"""
    global _signature
    signature = (
        config.log_level(),
        config.log_format(),
        config.log_file(),
        config.log_max_bytes(),
        config.log_backup_count(),
    )
    if not force and _signature == signature:
        return

    level = getattr(logging, signature[0], logging.INFO)
    formatter = build_formatter()
    root = logging.getLogger()

    _remove_app_handlers(root)
    root.setLevel(level)

    console = logging.StreamHandler(_DynamicStdout())  # type: ignore[arg-type]
    console.setLevel(level)
    console.setFormatter(formatter)
    console.addFilter(RequestIdFilter())
    console._app_handler = True  # type: ignore[attr-defined]
    root.addHandler(console)

    log_file = signature[2]
    if log_file:
        try:
            path = Path(log_file)
            path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(
                path,
                maxBytes=signature[3],
                backupCount=signature[4],
                encoding="utf-8",
                delay=True,
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            file_handler.addFilter(RequestIdFilter())
            file_handler._app_handler = True  # type: ignore[attr-defined]
            root.addHandler(file_handler)
        except OSError as exc:
            logging.getLogger(__name__).warning(
                "无法创建日志文件处理器，仅输出到控制台",
                extra={"log_file": log_file, "error": f"{type(exc).__name__}: {exc}"},
            )

    _attach_uvicorn_loggers()
    _silence_noisy_loggers()
    _signature = signature
