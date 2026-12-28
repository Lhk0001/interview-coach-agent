"""题库 MCP 服务（stdio）：向面试 Agent 暴露岗位题库检索与岗位技能查询工具。

独立子进程运行：``python -m backend.mcp_server``，由 ``backend/mcp_client.py`` 通过
官方 MCP SDK 的 stdio 传输拉起；不监听端口、不访问网络、不依赖数据库，数据来自
``backend/skill_packs/`` 下的 JSON 文件。工具均为只读查询，可安全重复调用。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from mcp.server.fastmcp import FastMCP

from . import skills

MAX_LIMIT = 8
_QUERY_SPLIT = re.compile(r"[\s,，。；;、/|？?！!（）()]+")

mcp = FastMCP("interview-question-bank")


def _tokens(query: str) -> List[str]:
    return [token.lower() for token in _QUERY_SPLIT.split((query or "").strip()) if token]


def _search(job_role: str, query: str = "", limit: int = 3) -> List[Dict[str, Any]]:
    """按岗位 + 关键词检索题库：先限定到匹配岗位，再按关键词命中数排序。"""
    try:
        size = int(limit)
    except (TypeError, ValueError):
        size = 3
    size = max(1, min(MAX_LIMIT, size))
    role_name, _ = skills.match_role(job_role)
    bank = skills.question_bank()
    pool = [item for item in bank if item.get("role") == role_name]
    if not pool:
        pool = bank
    terms = _tokens(query)
    full = (query or "").strip().lower()
    ranked: List[tuple] = []
    for index, item in enumerate(pool):
        haystack = " ".join(
            [
                str(item.get("question") or ""),
                str(item.get("type") or ""),
                " ".join(str(tag) for tag in (item.get("tags") or [])),
            ]
        ).lower()
        score = 0
        if terms:
            score += sum(1 for term in terms if term in haystack)
            if full and full in haystack:
                score += 2
        else:
            # 未给关键词时按题库顺序返回该岗位的参考题
            score = 1
        if score > 0:
            ranked.append((-score, index, item))
    ranked.sort(key=lambda row: (row[0], row[1]))
    return [
        {
            "id": str(item.get("id") or ""),
            "role": str(item.get("role") or ""),
            "type": str(item.get("type") or ""),
            "tags": [str(tag) for tag in (item.get("tags") or [])],
            "question": str(item.get("question") or ""),
        }
        for _, _, item in ranked[:size]
    ]


def _role_skill(job_role: str) -> Dict[str, Any]:
    info = skills.resolve(job_role)
    return {
        "job_role": info["job_role"],
        "role_name": info["role_name"],
        "role_matched": info["role_matched"],
        "focus": info["focus"],
        "question_angles": info["question_angles"],
        "weights": info["weights"],
        "tips": info["tips"],
    }


@mcp.tool()
def search_questions(job_role: str, query: str = "", limit: int = 3) -> str:
    """按岗位与关键词检索面试题库，返回参考题目 JSON（含 id、role、type、tags、question）。

    job_role 传当前面试的应聘岗位（支持别名匹配，如「后端」「大模型」）；
    query 传想考察的知识点或能力关键词（可留空，留空按岗位题库顺序返回）；
    limit 为返回条数（1~8，默认 3）。
    """
    items = _search(job_role, query, limit)
    return json.dumps(
        {"job_role": job_role, "query": query, "total": len(items), "questions": items},
        ensure_ascii=False,
    )


@mcp.tool()
def get_role_skill(job_role: str) -> str:
    """查询岗位技能包：核心考察能力、建议出题角度、评分维度权重与面试官提示（JSON）。

    job_role 传当前面试的应聘岗位；未命中预设岗位时返回通用岗位技能包。
    """
    return json.dumps(_role_skill(job_role), ensure_ascii=False)


if __name__ == "__main__":
    mcp.run(transport="stdio")
