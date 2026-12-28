"""大模型调用封装：兼容 OpenAI 接口协议的模型服务 + 无 Key 时自动降级为 Mock 模式。"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

from . import config

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """大模型调用异常。"""


def parse_json(text: str) -> Dict[str, Any]:
    """从模型输出中稳健地解析 JSON 对象（容忍 ```json 代码块与前后多余文字）。"""
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end <= start:
            logger.warning(
                "模型返回内容不是合法 JSON",
                extra={"preview": raw[:120], "length": len(raw)},
            )
            raise LLMError(f"模型返回内容不是合法 JSON：{raw[:120]}") from None
        try:
            data = json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            logger.warning(
                "模型返回的 JSON 无法解析",
                extra={"preview": raw[:120], "error": str(exc)},
            )
            raise LLMError(f"模型返回的 JSON 无法解析：{exc}") from exc
    if not isinstance(data, dict):
        logger.warning("模型返回的 JSON 不是对象类型", extra={"type": type(data).__name__})
        raise LLMError("模型返回的 JSON 不是对象类型")
    return data


class LLMClient:
    """对 OpenAI 兼容 Chat Completions 接口的薄封装。"""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = config.DEFAULT_BASE_URL,
        model: str = config.DEFAULT_MODEL,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or config.DEFAULT_BASE_URL).strip()
        self.model = (model or config.DEFAULT_MODEL).strip()
        self.timeout = timeout
        self._client = None
        if self.api_key:
            try:
                from openai import OpenAI
            except ImportError as exc:  # pragma: no cover
                raise LLMError("缺少 openai 依赖，请先在项目根目录执行 uv sync") from exc
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url,
                timeout=timeout,
                max_retries=1,
            )

    @property
    def mock(self) -> bool:
        """未配置可用 API Key 时进入 Mock 模式。"""
        return self._client is None

    def complete(
        self,
        messages: List[Dict[str, Any]],
        temperature: float = 0.7,
        max_tokens: int = 1200,
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """调用一次 Chat Completions，返回 ``{"content", "tool_calls"}``（支持 function calling）。

        传入 ``tools`` 时启用工具调用；``tool_calls`` 每项含 ``id / name / arguments``（原始 JSON 字符串）。
        """
        if self._client is None:
            logger.warning("Mock 模式下调用了大模型接口", extra={"model": self.model})
            raise LLMError("当前为 Mock 模式，未配置大模型 API Key")
        prompt_chars = sum(len(str(item.get("content", ""))) for item in messages)
        start = time.perf_counter()
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            resp = self._client.chat.completions.create(**kwargs)
            latency_ms = round((time.perf_counter() - start) * 1000, 1)
            choice = resp.choices[0] if resp.choices else None
            message = choice.message if choice else None
            content = (message.content or "").strip() if message else ""
            raw_calls = getattr(message, "tool_calls", None) if message else None
            tool_calls: List[Dict[str, str]] = []
            for call in raw_calls or []:
                function = getattr(call, "function", None)
                if function is None:
                    continue
                tool_calls.append(
                    {
                        "id": str(getattr(call, "id", "") or ""),
                        "name": str(getattr(function, "name", "") or ""),
                        "arguments": str(getattr(function, "arguments", "") or "{}"),
                    }
                )
            usage = getattr(resp, "usage", None)
            finish_reason = getattr(choice, "finish_reason", None)
        except Exception as exc:  # openai 的各类异常统一包装
            logger.error(
                "大模型调用失败",
                extra={
                    "model": self.model,
                    "latency_ms": round((time.perf_counter() - start) * 1000, 1),
                    "prompt_chars": prompt_chars,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            raise LLMError(f"大模型调用失败：{exc}") from exc
        if not content and not tool_calls:
            logger.warning(
                "大模型返回空内容",
                extra={
                    "model": self.model,
                    "latency_ms": latency_ms,
                    "finish_reason": finish_reason,
                },
            )
            raise LLMError("大模型返回了空内容")
        logger.info(
            "大模型调用完成",
            extra={
                "model": self.model,
                "latency_ms": latency_ms,
                "prompt_chars": prompt_chars,
                "response_chars": len(content),
                "tool_calls": len(tool_calls),
                "tool_names": ",".join(item["name"] for item in tool_calls) or None,
                "finish_reason": finish_reason,
                "prompt_tokens": getattr(usage, "prompt_tokens", None),
                "completion_tokens": getattr(usage, "completion_tokens", None),
                "temperature": temperature,
                "max_tokens": max_tokens,
            },
        )
        return {"content": content, "tool_calls": tool_calls}

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1200,
    ) -> str:
        reply = self.complete(messages, temperature=temperature, max_tokens=max_tokens)
        if not reply["content"]:
            raise LLMError("大模型仅返回工具调用，未返回文本内容")
        return str(reply["content"])

    def chat_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1600,
    ) -> Dict[str, Any]:
        return parse_json(self.chat(messages, temperature=temperature, max_tokens=max_tokens))


def build_llm(user_id: Optional[str] = None) -> LLMClient:
    """按当前请求上下文与用户（可选）配置构造客户端。LLM_MODE=mock 可强制 Mock。"""
    settings = config.llm_settings(user_id)
    return LLMClient(
        api_key=str(settings["api_key"]),
        base_url=str(settings["base_url"]),
        model=str(settings["model"]),
    )
