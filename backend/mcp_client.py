"""MCP stdio 客户端：每个进程复用一条持久会话，对同步 Agent 代码暴露同步接口。

设计要点：
- 官方 MCP SDK 的客户端是 async API，而面试 Agent 是同步状态机（在 FastAPI 线程池里跑）；
- 首次使用时在后台线程启动独立事件循环，通过 ``stdio_client`` 拉起
  ``python -m backend.mcp_server`` 并完成 initialize；
- 调用方用线程安全的方式把 ``list_tools`` / ``call_tool`` 投递到会话所在事件循环，
  再以 ``concurrent.futures.Future`` 等待结果（受 ``MCP_TIMEOUT_SECONDS`` 限制）；
- 任何异常只让本次调用失败并记录日志，不向上拖垮面试；应用关闭或测试结束时调用
  ``shutdown()`` 回收子进程。
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import os
import sys
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
_SENTINEL = object()
_LIST_TOOLS = "__list_tools__"


class McpError(RuntimeError):
    """MCP 服务不可用、调用超时或工具执行失败。"""


class McpToolClient:
    """持久化 MCP stdio 会话的同步客户端（线程安全地串行投递请求）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._queue: Optional[asyncio.Queue] = None
        self._ready = threading.Event()
        self._start_error: Optional[BaseException] = None

    # ------------------------------ 生命周期 ------------------------------

    def _ensure_started(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready.clear()
            self._start_error = None
            self._thread = threading.Thread(
                target=self._thread_main, name="mcp-tool-client", daemon=True
            )
            self._thread.start()
        timeout = config.mcp_timeout_seconds()
        if not self._ready.wait(timeout=timeout):
            raise McpError(f"MCP 服务启动超时（>{timeout} 秒）")
        if self._start_error is not None:
            raise McpError(f"MCP 服务不可用：{self._start_error}")

    def _thread_main(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._serve())
        except BaseException as exc:  # pragma: no cover - 兜底保护
            if not self._ready.is_set():
                self._start_error = exc
                self._ready.set()
            logger.warning(
                "MCP 客户端事件循环异常退出",
                extra={"error": f"{type(exc).__name__}: {exc}"},
            )
        finally:
            try:
                loop.close()
            except Exception:  # pragma: no cover
                pass

    async def _serve(self) -> None:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        request_queue: asyncio.Queue = asyncio.Queue()
        self._queue = request_queue
        timeout = config.mcp_timeout_seconds()
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "backend.mcp_server"],
            cwd=str(ROOT_DIR),
            env=env,
        )
        errlog = open(os.devnull, "w", encoding="utf-8")
        try:
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(
                    read,
                    write,
                    read_timeout_seconds=timedelta(seconds=timeout),
                ) as session:
                    await session.initialize()
                    self._ready.set()
                    while True:
                        item = await request_queue.get()
                        if item is _SENTINEL:
                            break
                        future, name, arguments = item
                        try:
                            if name == _LIST_TOOLS:
                                result = await session.list_tools()
                            else:
                                result = await session.call_tool(name, arguments or {})
                        except Exception as exc:
                            if not future.done():
                                future.set_exception(exc)
                        else:
                            if not future.done():
                                future.set_result(result)
        except BaseException as exc:
            if not self._ready.is_set():
                self._start_error = exc
            else:
                logger.warning(
                    "MCP 会话中断",
                    extra={"error": f"{type(exc).__name__}: {exc}"},
                )
        finally:
            errlog.close()
            self._fail_pending(request_queue, self._start_error or McpError("MCP 服务已关闭"))
            self._ready.set()

    @staticmethod
    def _fail_pending(request_queue: asyncio.Queue, exc: BaseException) -> None:
        while True:
            try:
                item = request_queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            if item is _SENTINEL:
                continue
            future, _, _ = item
            if not future.done():
                future.set_exception(McpError(f"MCP 服务不可用：{exc}"))

    def _submit(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        self._ensure_started()
        loop = self._loop
        request_queue = self._queue
        if loop is None or request_queue is None or not loop.is_running():
            raise McpError("MCP 会话未就绪")
        future: concurrent.futures.Future = concurrent.futures.Future()
        try:
            loop.call_soon_threadsafe(request_queue.put_nowait, (future, name, arguments))
        except RuntimeError as exc:
            raise McpError("MCP 会话已关闭") from exc
        timeout = config.mcp_timeout_seconds()
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError as exc:
            raise McpError(f"MCP 工具调用超时（>{timeout} 秒）") from exc

    def shutdown(self) -> None:
        """发送结束信号并等待后台线程退出，回收 MCP 子进程。"""
        with self._lock:
            thread = self._thread
            loop = self._loop
            request_queue = self._queue
        if thread is not None and loop is not None and request_queue is not None:
            try:
                if loop.is_running():
                    loop.call_soon_threadsafe(request_queue.put_nowait, _SENTINEL)
            except RuntimeError:
                pass
            thread.join(timeout=5)
        with self._lock:
            if self._thread is thread:
                self._thread = None
                self._loop = None
                self._queue = None
            self._ready.clear()
            self._start_error = None

    # ------------------------------ 对外能力 ------------------------------

    def list_tools(self) -> List[Dict[str, Any]]:
        """获取 MCP 工具列表，统一为 ``{name, description, input_schema}``。"""
        result = self._submit(_LIST_TOOLS)
        tools: List[Dict[str, Any]] = []
        for tool in getattr(result, "tools", None) or []:
            name = str(getattr(tool, "name", "") or "").strip()
            if not name:
                continue
            schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None)
            tools.append(
                {
                    "name": name,
                    "description": str(getattr(tool, "description", "") or ""),
                    "input_schema": schema if isinstance(schema, dict) else {"type": "object", "properties": {}},
                }
            )
        return tools

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        """调用 MCP 工具，返回文本内容；工具侧报错时抛 McpError。"""
        result = self._submit(name, arguments or {})
        parts: List[str] = []
        for item in getattr(result, "content", None) or []:
            text = getattr(item, "text", None)
            if text:
                parts.append(str(text))
        text = "\n".join(parts)
        if getattr(result, "isError", False) or getattr(result, "is_error", False):
            raise McpError(text or f"工具 {name} 执行失败")
        return text


_client: Optional[McpToolClient] = None
_client_lock = threading.Lock()


def get_client() -> McpToolClient:
    """获取全局 MCP 客户端（懒启动，每进程一个子进程）。"""
    global _client
    with _client_lock:
        if _client is None:
            _client = McpToolClient()
        return _client


def shutdown() -> None:
    """关闭全局 MCP 会话并回收子进程（应用关闭 / 测试结束时调用）。"""
    global _client
    with _client_lock:
        client = _client
        _client = None
    if client is not None:
        client.shutdown()
