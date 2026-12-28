"""Agent 工具层：把 MCP 题库工具转成 OpenAI function calling，并实现 tool-calling 循环。

- 工具开关关闭（``AGENT_TOOLS_ENABLED=0`` / 轮数为 0）、MCP 启动失败或工具列表为空时，
  自动退化为普通 JSON 调用，不影响面试主流程；
- MCP 故障后 60 秒内不再重试启动，避免每轮都等待启动超时；
- 模型请求 tool call 时由本模块调用 MCP 工具并回填结果，最多 ``AGENT_TOOL_MAX_ROUNDS`` 轮，
  最后一轮强制不带工具，要求模型输出最终 JSON。
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional

from . import config, mcp_client
from .llm import LLMClient, LLMError, parse_json

logger = logging.getLogger(__name__)

MAX_TOOL_RESULT_CHARS = 4000
MCP_BACKOFF_SECONDS = 60.0

_cache_lock = threading.Lock()
_tool_specs: Optional[List[Dict[str, Any]]] = None
_unavailable_until = 0.0


def reset_cache() -> None:
    """清空工具列表缓存与失败退避（测试隔离或 MCP 恢复后调用）。"""
    global _tool_specs, _unavailable_until
    with _cache_lock:
        _tool_specs = None
        _unavailable_until = 0.0


def openai_tools() -> List[Dict[str, Any]]:
    """从 MCP 服务获取工具并转换为 OpenAI tools schema；不可用时返回空列表。"""
    global _tool_specs, _unavailable_until
    if not config.agent_tools_enabled() or config.agent_tool_max_rounds() <= 0:
        return []
    with _cache_lock:
        if _tool_specs is not None:
            return _tool_specs
        if time.monotonic() < _unavailable_until:
            return []
    try:
        specs = mcp_client.get_client().list_tools()
    except Exception as exc:
        with _cache_lock:
            _unavailable_until = time.monotonic() + MCP_BACKOFF_SECONDS
        logger.warning(
            "MCP 工具不可用，暂时退化为无工具模式",
            extra={"error": f"{type(exc).__name__}: {exc}"},
        )
        return []
    converted: List[Dict[str, Any]] = []
    for spec in specs:
        name = str(spec.get("name") or "").strip()
        if not name:
            continue
        schema = spec.get("input_schema")
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": str(spec.get("description") or ""),
                    "parameters": schema
                    if isinstance(schema, dict)
                    else {"type": "object", "properties": {}},
                },
            }
        )
    if not converted:
        with _cache_lock:
            _unavailable_until = time.monotonic() + MCP_BACKOFF_SECONDS
        logger.warning("MCP 未返回可用工具，暂时退化为无工具模式")
        return []
    with _cache_lock:
        _tool_specs = converted
    return converted


def prompt_hint() -> str:
    """给模型的工具使用提示；无可用工具时返回空串（不改变原提示词）。"""
    names = [item["function"]["name"] for item in openai_tools()]
    if not names:
        return ""
    return (
        "【可用工具】你可以按需调用 "
        + "、".join(names)
        + "（例如先检索岗位题库参考题目、避免与常见题重复）；"
        "工具返回内容仅供参考，最终仍只输出题目要求的 JSON，不要输出工具调用过程。"
    )


def _parse_arguments(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def run_tool_call(
    name: str, arguments: Any, log_extra: Optional[Dict[str, Any]] = None
) -> str:
    """执行一次 MCP 工具调用；失败时把错误作为文本回填给模型，不中断面试。"""
    extra = dict(log_extra or {})
    args = _parse_arguments(arguments)
    try:
        text = mcp_client.get_client().call_tool(name, args)
    except Exception as exc:
        logger.warning(
            "工具调用失败，已回填错误给模型",
            extra={**extra, "tool": name, "error": f"{type(exc).__name__}: {exc}"},
        )
        return json.dumps({"error": f"工具 {name} 调用失败：{exc}"}, ensure_ascii=False)
    if len(text) > MAX_TOOL_RESULT_CHARS:
        text = text[:MAX_TOOL_RESULT_CHARS] + "（结果过长已截断）"
    logger.info("工具调用完成", extra={**extra, "tool": name, "result_chars": len(text)})
    return text


def chat_json_with_tools(
    llm: LLMClient,
    messages: List[Dict[str, Any]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 1200,
    log_extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """带工具循环的结构化调用：模型可先调用 MCP 工具，再输出目标 JSON。"""
    if not hasattr(llm, "complete"):
        return llm.chat_json(messages, temperature=temperature, max_tokens=max_tokens)
    extra = dict(log_extra or {})
    tools = openai_tools()
    max_rounds = config.agent_tool_max_rounds() if tools else 0
    conversation: List[Dict[str, Any]] = list(messages)
    for round_no in range(max_rounds + 1):
        allow_tools = bool(tools) and round_no < max_rounds
        reply = llm.complete(
            conversation,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools if allow_tools else None,
        )
        calls = reply.get("tool_calls") or []
        if allow_tools and calls:
            conversation.append(
                {
                    "role": "assistant",
                    "content": reply.get("content") or "",
                    "tool_calls": [
                        {
                            "id": call["id"],
                            "type": "function",
                            "function": {
                                "name": call["name"],
                                "arguments": call.get("arguments") or "{}",
                            },
                        }
                        for call in calls
                    ],
                }
            )
            logger.info(
                "模型请求调用工具",
                extra={**extra, "round": round_no + 1, "tools": [call["name"] for call in calls]},
            )
            for call in calls:
                result = run_tool_call(call["name"], call.get("arguments"), log_extra=extra)
                conversation.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": result}
                )
            continue
        return parse_json(reply.get("content") or "")
    raise LLMError("工具调用轮次已用尽，模型未返回结果")
