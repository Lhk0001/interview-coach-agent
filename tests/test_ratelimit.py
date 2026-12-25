from __future__ import annotations

from fastapi.testclient import TestClient

from backend import main
from backend.ratelimit import SlidingWindowLimiter


def test_sliding_window_limiter_counts_and_expires():
    limiter = SlidingWindowLimiter(window_seconds=60.0)
    assert limiter.allow("ip-1", 2, now=0.0) is True
    assert limiter.allow("ip-1", 2, now=1.0) is True
    assert limiter.allow("ip-1", 2, now=2.0) is False  # 同一窗口超额
    assert limiter.allow("ip-2", 2, now=2.0) is True  # 不同 key 互不影响
    assert limiter.allow("ip-1", 2, now=61.0) is True  # 窗口滑过后恢复
    assert limiter.allow("ip-1", 0, now=62.0) is True  # limit<=0 关闭限流


def test_auth_rate_limit_returns_429(monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "2")
    main._auth_limiter.reset()
    try:
        with TestClient(main.app) as client:
            first = client.post("/api/auth/register", json={"username": "ratelimited", "password": "rl-pass-123"})
            assert first.status_code == 201
            second = client.post("/api/auth/login", json={"username": "ratelimited", "password": "wrong-pass-123"})
            assert second.status_code == 401
            third = client.post("/api/auth/login", json={"username": "ratelimited", "password": "rl-pass-123"})
            assert third.status_code == 429
            assert "频繁" in third.json()["detail"]
    finally:
        main._auth_limiter.reset()
