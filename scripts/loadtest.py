"""轻量压测脚本：并发打接口，观察吞吐与延迟（无额外依赖，仅用 httpx + 标准库）。

用法（服务已启动，Mock 模式或真实 Key 均可）：
    uv run python scripts/loadtest.py --url http://127.0.0.1:8100 --concurrency 20 --duration 10
    uv run python scripts/loadtest.py --url http://127.0.0.1:8100 --concurrency 5 --duration 15 --mode stream

模式：
    health  只打 /api/health —— 看单进程事件循环的纯吞吐上限
    api     注册临时账号后循环查会话列表 —— 含 DB + 认证的普通接口
    stream  注册临时账号，新建会话后反复发送流式回答（SSE） —— 看并发流式对话能力
            （真实 Key 时受上游大模型限流影响；Mock 模式看服务端自身能力）
"""
from __future__ import annotations

import argparse
import asyncio
import random
import string
import time
from typing import List

import httpx


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(len(ordered) * pct / 100))
    return ordered[index]


def _report(name: str, latencies: List[float], started: float, errors: int) -> None:
    elapsed = max(time.perf_counter() - started, 1e-6)
    total = len(latencies) + errors
    print(f"\n[{name}] 总请求 {total} | 成功 {len(latencies)} | 失败 {errors} | 耗时 {elapsed:.1f}s")
    if latencies:
        print(
            f"  吞吐 {len(latencies) / elapsed:.1f} req/s | "
            f"平均 {sum(latencies) / len(latencies):.0f}ms | "
            f"p50 {_percentile(latencies, 50):.0f}ms | "
            f"p95 {_percentile(latencies, 95):.0f}ms | "
            f"p99 {_percentile(latencies, 99):.0f}ms"
        )


def _random_username() -> str:
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return f"loadtest_{suffix}"


async def _register(client: httpx.AsyncClient) -> None:
    res = await client.post(
        "/api/auth/register",
        json={"username": _random_username(), "password": "LoadTest-pass-123"},
    )
    res.raise_for_status()


async def _health_worker(client: httpx.AsyncClient, deadline: float, lat: List[float], err: List[int]) -> None:
    while time.perf_counter() < deadline:
        t0 = time.perf_counter()
        try:
            res = await client.get("/api/health")
            res.raise_for_status()
            lat.append((time.perf_counter() - t0) * 1000)
        except Exception:
            err[0] += 1


async def _api_worker(client: httpx.AsyncClient, deadline: float, lat: List[float], err: List[int]) -> None:
    try:
        await _register(client)
    except Exception:
        err[0] += 1
        return
    while time.perf_counter() < deadline:
        t0 = time.perf_counter()
        try:
            res = await client.get("/api/sessions", params={"limit": 20})
            res.raise_for_status()
            lat.append((time.perf_counter() - t0) * 1000)
        except Exception:
            err[0] += 1


async def _ensure_session(client: httpx.AsyncClient) -> str:
    res = await client.post("/api/sessions", json={"job_role": "后端工程师", "max_questions": 10})
    res.raise_for_status()
    return res.json()["session"]["id"]


async def _stream_worker(client: httpx.AsyncClient, deadline: float, lat: List[float], err: List[int]) -> None:
    await _register(client)
    session_id = await _ensure_session(client)
    while time.perf_counter() < deadline:
        t0 = time.perf_counter()
        finished = False
        try:
            async with client.stream(
                "POST",
                f"/api/sessions/{session_id}/answer/stream",
                json={"content": "我在项目中负责接口性能优化，把响应时间从 800ms 降到 200ms。"},
                timeout=120.0,
            ) as res:
                res.raise_for_status()
                async for line in res.aiter_lines():
                    if line.startswith("data:"):
                        if '"type": "done"' in line and '"action": "finished"' in line:
                            finished = True
            lat.append((time.perf_counter() - t0) * 1000)
        except Exception:
            err[0] += 1
        if finished:
            session_id = await _ensure_session(client)


async def run(base_url: str, mode: str, concurrency: int, duration: float) -> None:
    base_url = base_url.rstrip("/")
    deadline = time.perf_counter() + duration
    lat: List[float] = []
    err = [0]
    started = time.perf_counter()

    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as probe:
        # 压测前先确认服务可达
        try:
            (await probe.get("/api/health")).raise_for_status()
        except Exception as exc:  # pragma: no cover
            raise SystemExit(f"服务不可达：{base_url}（{exc}）") from exc

    if mode == "health":
        target = _health_worker
    elif mode == "api":
        target = _api_worker
    else:
        target = _stream_worker

    # 每个 worker 独立客户端（独立 cookie）；stream 模式下各自注册独立账号
    clients = [httpx.AsyncClient(base_url=base_url, timeout=130.0) for _ in range(concurrency)]
    workers = [
        asyncio.create_task(target(own, deadline, lat, err)) for own in clients
    ]
    try:
        await asyncio.wait_for(asyncio.gather(*workers), timeout=duration + 20)
    except asyncio.TimeoutError:
        # 个别请求卡住时不无限等待：取消剩余任务并按已完成的结果汇报
        for worker in workers:
            worker.cancel()
        print("（部分请求超过等待上限仍未返回，已按已完成结果统计）")
    for own in clients:
        try:
            await asyncio.wait_for(own.aclose(), timeout=3)
        except Exception:
            pass
    _report(mode, lat, started, err[0])


def main() -> None:
    parser = argparse.ArgumentParser(description="interview-coach-agent 轻量压测")
    parser.add_argument("--url", default="http://127.0.0.1:8100", help="目标服务地址")
    parser.add_argument("--mode", choices=["health", "api", "stream"], default="health")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=float, default=10.0, help="持续时间（秒）")
    args = parser.parse_args()
    asyncio.run(run(args.url, args.mode, args.concurrency, args.duration))


if __name__ == "__main__":
    main()
