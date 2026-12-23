"""大模型调用封装：兼容 OpenAI 接口协议的模型服务 + 无 Key 时自动降级为 Mock 模式。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
MOCK_MODEL = "mock-interviewer"


class LLMError(RuntimeError):
    """大模型调用异常。"""


def load_env() -> None:
    """加载项目根目录下的 .env（不覆盖已有环境变量）。"""
    if load_dotenv is not None and ENV_FILE.exists():
        load_dotenv(ENV_FILE, override=False)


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
            raise LLMError(f"模型返回内容不是合法 JSON：{raw[:120]}")
        try:
            data = json.loads(raw[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError(f"模型返回的 JSON 无法解析：{exc}") from exc
    if not isinstance(data, dict):
        raise LLMError("模型返回的 JSON 不是对象类型")
    return data


class LLMClient:
    """对 OpenAI 兼容 Chat Completions 接口的薄封装。"""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or DEFAULT_BASE_URL).strip()
        self.model = (model or DEFAULT_MODEL).strip()
        self.timeout = timeout
        self._client = None
        if self.api_key:
            try:
                from openai import OpenAI
            except ImportError as exc:  # pragma: no cover
                raise LLMError("缺少 openai 依赖，请先执行 pip install -r requirements.txt") from exc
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

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1200,
    ) -> str:
        if self._client is None:
            raise LLMError("当前为 Mock 模式，未配置大模型 API Key")
        try:
            resp = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        except Exception as exc:  # openai 的各类异常统一包装
            raise LLMError(f"大模型调用失败：{exc}") from exc
        if not content:
            raise LLMError("大模型返回了空内容")
        return content

    def chat_json(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1600,
    ) -> Dict[str, Any]:
        return parse_json(self.chat(messages, temperature=temperature, max_tokens=max_tokens))


def build_llm() -> LLMClient:
    """根据环境变量构造客户端。LLM_MODE=mock 可强制使用 Mock 模式。"""
    load_env()
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).strip()
    model = (os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip()
    mode = (os.getenv("LLM_MODE") or "auto").strip().lower()
    if mode == "mock" or not api_key or api_key.startswith("sk-xxx") or api_key.startswith("your-"):
        return LLMClient(api_key="", base_url=base_url, model=MOCK_MODEL)
    return LLMClient(api_key=api_key, base_url=base_url, model=model)
