"""极简内存限流：按客户端 IP 统计滑动窗口内请求数，拦住登录 / 注册的暴力请求。

登录 / 注册要走 scrypt（CPU 密集，约 30-60ms/次），无限制时少量脚本即可把 2 核打满。
仅进程内计数：多 worker 各自计数（实际阈值 × worker 数），用于挡脚本足够。
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Dict, List


class SlidingWindowLimiter:
    """滑动窗口计数限流：同一 key 在 window_seconds 内最多放行 limit 次。"""

    def __init__(self, window_seconds: float = 60.0, max_keys: int = 4096) -> None:
        self.window = window_seconds
        self.max_keys = max_keys
        self._hits: "OrderedDict[str, List[float]]" = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, now: float | None = None) -> bool:
        """limit <= 0 时不限流；放行返回 True，超出窗口上限返回 False。"""
        if limit <= 0:
            return True
        now = time.monotonic() if now is None else now
        cutoff = now - self.window
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(hits) >= limit:
                self._hits[key] = hits
                self._hits.move_to_end(key)
                return False
            hits.append(now)
            self._hits[key] = hits
            self._hits.move_to_end(key)
            # 防止大量随机 IP 撑爆内存：超过上限时淘汰最久未使用的 key
            while len(self._hits) > self.max_keys:
                self._hits.popitem(last=False)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
