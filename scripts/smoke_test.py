"""端到端冒烟测试：以 Mock 模式启动后端，通过真实 HTTP 接口走通完整面试流程。

用法（项目根目录）：
    .venv\\Scripts\\python.exe scripts\\smoke_test.py
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.getenv("SMOKE_PORT", "8010"))
BASE = f"http://127.0.0.1:{PORT}"
COOKIE_JAR = http.cookiejar.CookieJar()
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(COOKIE_JAR))

LONG_ANSWER_1 = (
    "在项目中，我负责检索链路优化：首先用 BGE-M3 替换原有向量模型，使召回率从 72% 提升到 89%；"
    "其次引入重排序模型，Top5 命中率提升 12%；最后通过问题改写降低无答案比例。"
    "最终首答准确率提升了 15%，响应耗时控制在 1.2 秒内。"
)
LONG_ANSWER_2 = (
    "我们的做法是：首先建立 200 条金标评测集，覆盖检索命中率、答案忠实度、引用准确率三类指标；"
    "其次用离线评测加线上 A/B 实验结合的方式，每周回归一次；"
    "最后根据失败样本迭代提示词与检索策略，使整体准确率从 70% 提升到 85%。"
)


def call(method: str, path: str, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with OPENER.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def wait_ready(timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            status, _ = call("GET", "/api/health")
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def main() -> int:
    env = os.environ.copy()
    env.update(
        {
            "LLM_MODE": "mock",
            "PYTHONIOENCODING": "utf-8",
            "LOG_LEVEL": "WARNING",
            "LOG_FILE": "",
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
    )
    try:
        assert wait_ready(), "后端启动超时"
        status, health = call("GET", "/api/health")
        assert status == 200 and health["mode"] == "mock", health
        print("[0/8] 健康检查通过：", health)

        username = f"smoke_{uuid.uuid4().hex[:8]}"
        status, reg = call(
            "POST",
            "/api/auth/register",
            {"username": username, "password": "smoke-pass-123"},
        )
        assert status == 201 and reg["user"]["username"] == username, reg
        status, me = call("GET", "/api/auth/me")
        assert status == 200 and me["user"]["username"] == username, me
        print("[1/8] 注册并登录（Cookie 会话）通过：", username)

        status, presets = call("GET", "/api/presets")
        assert status == 200 and len(presets["roles"]) >= 5 and presets["dimensions"], presets
        print("[2/8] 预设配置读取通过：", len(presets["roles"]), "个岗位预设")

        status, detail = call(
            "POST",
            "/api/sessions",
            {
                "job_role": "AI应用开发工程师",
                "level": "中级",
                "interview_type": "综合面",
                "difficulty": "中等",
                "max_questions": 3,
            },
        )
        assert status == 201, detail
        sid = detail["session"]["id"]
        assert detail["session"]["status"] == "ongoing" and detail["messages"], detail
        print("[3/8] 创建面试会话通过：", sid)

        status, res = call("POST", f"/api/sessions/{sid}/answer", {"content": "做过 RAG 项目。"})
        assert status == 200 and res["action"] == "followup", res
        assert res["evaluation"]["score"] < 60, res["evaluation"]
        print("[4/8] 短回答触发追问通过：", res["evaluation"]["score"], "分")

        status, res = call("POST", f"/api/sessions/{sid}/answer", {"content": LONG_ANSWER_1})
        assert status == 200 and res["action"] == "next", res
        assert len(res["detail"]["messages"]) > 0, res
        print("[5/8] 补充回答后进入下一题通过：", res["evaluation"]["score"], "分")

        status, res = call("POST", f"/api/sessions/{sid}/hint")
        assert status == 200 and res["hint"], res
        print("[6/8] 获取提示通过")

        status, res = call("POST", f"/api/sessions/{sid}/answer", {"content": LONG_ANSWER_2})
        assert status == 200, res
        status, res = call("POST", f"/api/sessions/{sid}/skip")
        assert status == 200 and res["action"] == "finished", res
        report = res["detail"]["report"]
        assert res["detail"]["session"]["status"] == "finished", res["detail"]["session"]
        assert report and report["overall_score"] > 0 and report["suggestions"], report
        assert report["dimensions"] and report["question_summaries"], report
        print("[7/8] 跳过剩余题目并自动生成报告通过：综合得分", report["overall_score"])

        status, lst = call("GET", "/api/sessions")
        assert any(s["id"] == sid for s in lst["sessions"]), lst
        status, detail = call("GET", f"/api/sessions/{sid}")
        assert status == 200 and detail["report"], detail
        status, _ = call("DELETE", f"/api/sessions/{sid}")
        assert status == 200
        status, _ = call("GET", f"/api/sessions/{sid}")
        assert status == 404
        print("[8/8] 会话列表 / 详情 / 删除通过")

        print("\n[OK] 冒烟测试全部通过")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
