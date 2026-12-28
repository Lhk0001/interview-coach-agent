"""岗位技能包：按岗位 / 面试类型 / 级别加载结构化面试官技能，拼装提示词片段。

数据在 ``backend/skill_packs/``（纯 JSON，随镜像打包）：
- ``roles.json``：岗位能力模型、出题角度、评分维度权重、面试官提示；
- ``strategies.json``：面试类型策略与级别预期；
- ``question_bank.json``：岗位题库（Mock 出题与 MCP 检索工具共用）。

岗位匹配顺序：精确名称 → 别名包含（忽略大小写）→ ``通用岗位`` 兜底；
权重按 5 个评分维度给出整数占比（合计 100），用于提示词与加权计分。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DIMENSIONS: Tuple[str, ...] = ("专业准确性", "逻辑结构", "实践深度", "表达沟通", "岗位匹配")
GENERIC_ROLE = "通用岗位"
DEFAULT_INTERVIEW_TYPE = "综合面"
DEFAULT_LEVEL = "中级"

DATA_DIR = Path(__file__).resolve().parent / "skill_packs"

_FALLBACK_ROLE: Dict[str, Any] = {
    "aliases": [],
    "focus": ["沟通表达与逻辑结构", "问题解决与学习能力", "团队协作与责任心", "岗位动机与职业规划"],
    "question_angles": ["自我介绍与经历匹配", "成就事件与压力应对", "协作冲突与学习方法", "岗位动机与稳定性"],
    "weights": {name: 20 for name in DIMENSIONS},
    "tips": "围绕真实经历提问，关注候选人的行为细节与复盘能力。",
}
_FALLBACK_STRATEGY: Dict[str, str] = {
    "guidance": "专业能力与综合素质并重，先看经历匹配，再看潜力与稳定性。",
    "followup_style": "根据回答质量灵活追问细节或思考深度。",
}
_FALLBACK_LEVEL: Dict[str, str] = {
    "expectation": "结合候选人级别调整题目深度，中级要求有真实案例与量化结果。"
}

_cache: Dict[str, Any] = {}
_cache_lock = threading.Lock()


class SkillConfigError(RuntimeError):
    """技能包文件缺失或格式错误。"""


def reset_cache() -> None:
    """清空技能包缓存（测试隔离或热更新数据文件后调用）。"""
    with _cache_lock:
        _cache.clear()


def _load_json(name: str) -> Any:
    with _cache_lock:
        if name in _cache:
            return _cache[name]
    path = DATA_DIR / name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SkillConfigError(f"技能包文件无法读取：{name}（{exc}）") from exc
    with _cache_lock:
        _cache[name] = data
    return data


def roles() -> Dict[str, Dict[str, Any]]:
    data = _load_json("roles.json")
    return data if isinstance(data, dict) else {}


def strategies() -> Dict[str, Any]:
    data = _load_json("strategies.json")
    return data if isinstance(data, dict) else {}


def question_bank() -> List[Dict[str, Any]]:
    data = _load_json("question_bank.json")
    items = data.get("questions") if isinstance(data, dict) else None
    return [item for item in (items or []) if isinstance(item, dict) and item.get("question")]


def match_role(job_role: str) -> Tuple[str, Dict[str, Any]]:
    """按岗位名匹配技能包：精确 → 别名包含 → 通用岗位兜底。返回 (包名, 包内容)。"""
    role = (job_role or "").strip()
    packs = roles()
    if role in packs:
        return role, packs[role]
    lowered = role.lower()
    if lowered:
        for name, pack in packs.items():
            if name == GENERIC_ROLE:
                continue
            for alias in pack.get("aliases") or []:
                alias_lower = str(alias).strip().lower()
                if alias_lower and (alias_lower in lowered or lowered in alias_lower):
                    return name, pack
    fallback = packs.get(GENERIC_ROLE) or _FALLBACK_ROLE
    return GENERIC_ROLE, fallback


def match_interview_type(interview_type: str) -> Tuple[str, Dict[str, str]]:
    guides = strategies().get("interview_types") or {}
    name = (interview_type or "").strip()
    if name in guides:
        return name, guides[name]
    return DEFAULT_INTERVIEW_TYPE, guides.get(DEFAULT_INTERVIEW_TYPE) or _FALLBACK_STRATEGY


def match_level(level: str) -> Tuple[str, str]:
    guides = strategies().get("levels") or {}
    name = (level or "").strip()
    if name in guides:
        return name, str(guides[name])
    value = guides.get(DEFAULT_LEVEL) or _FALLBACK_LEVEL["expectation"]
    return DEFAULT_LEVEL, str(value)


def _normalized_weights(pack: Dict[str, Any]) -> Dict[str, int]:
    raw = pack.get("weights") if isinstance(pack.get("weights"), dict) else {}
    weights: Dict[str, int] = {}
    for name in DIMENSIONS:
        try:
            value = int(raw.get(name, 0))
        except (TypeError, ValueError):
            value = 0
        weights[name] = max(0, value)
    total = sum(weights.values())
    if total <= 0:
        return {name: 20 for name in DIMENSIONS}
    if total != 100:
        # 配置手误时保持比例：把权重归一化到合计 100，保证提示词与计分稳定
        scaled = {name: int(round(value * 100 / total)) for name, value in weights.items()}
        diff = 100 - sum(scaled.values())
        if diff:
            top = max(scaled, key=lambda key: scaled[key])
            scaled[top] += diff
        return scaled
    return weights


def dimension_weights(job_role: str) -> Dict[str, int]:
    """岗位的评分维度权重（整数，合计 100）。"""
    _, pack = match_role(job_role)
    return _normalized_weights(pack)


def weighted_score(dims: Dict[str, Any], weights: Dict[str, int]) -> Optional[float]:
    """按岗位权重对可用维度分数加权；没有任何合法分数时返回 None。"""
    total = 0.0
    weight_sum = 0.0
    for name in DIMENSIONS:
        try:
            value = float(dims.get(name))
        except (TypeError, ValueError):
            continue
        weight = max(0.0, float(weights.get(name, 0)))
        if weight <= 0:
            continue
        total += value * weight
        weight_sum += weight
    if weight_sum <= 0:
        return None
    return round(total / weight_sum, 1)


def resolve(job_role: str, interview_type: str = DEFAULT_INTERVIEW_TYPE, level: str = DEFAULT_LEVEL) -> Dict[str, Any]:
    """汇总岗位技能包 + 面试类型策略 + 级别预期，供提示词、接口与 Mock 出题使用。"""
    role_name, pack = match_role(job_role)
    type_name, type_pack = match_interview_type(interview_type)
    level_name, level_expectation = match_level(level)
    return {
        "job_role": (job_role or "").strip(),
        "role_name": role_name,
        "role_matched": role_name != GENERIC_ROLE,
        "focus": [str(item) for item in (pack.get("focus") or [])],
        "question_angles": [str(item) for item in (pack.get("question_angles") or [])],
        "tips": str(pack.get("tips") or ""),
        "weights": _normalized_weights(pack),
        "interview_type": type_name,
        "type_guidance": str(type_pack.get("guidance") or ""),
        "followup_style": str(type_pack.get("followup_style") or ""),
        "level": level_name,
        "level_expectation": level_expectation,
    }


def build_prompt_block(job_role: str, interview_type: str, level: str) -> str:
    """拼装注入 system prompt 的【岗位技能包】段落。"""
    info = resolve(job_role, interview_type, level)
    weights_text = "、".join(
        f"{name} {info['weights'][name]}%" for name in DIMENSIONS
    )
    lines = [
        "【岗位技能包】",
        f"- 匹配岗位方向：{info['role_name']}",
        f"- 核心考察能力：{'；'.join(info['focus']) or '（未配置）'}",
        f"- 建议出题角度：{'；'.join(info['question_angles']) or '（未配置）'}",
        f"- 评分维度权重：{weights_text}（综合 score 可参考加权结果）",
        f"- 面试类型策略（{info['interview_type']}）：{info['type_guidance']}",
        f"- 追问风格：{info['followup_style']}",
        f"- 候选人级别预期（{info['level']}）：{info['level_expectation']}",
        f"- 面试官提示：{info['tips']}",
    ]
    return "\n".join(lines)


def mock_questions(job_role: str) -> List[str]:
    """按岗位技能包匹配题库中的 Mock 出题列表（别名匹配，兜底通用岗位）。"""
    role_name, _ = match_role(job_role)
    questions = [
        str(item["question"])
        for item in question_bank()
        if item.get("role") == role_name
    ]
    if questions:
        return questions
    return [
        str(item["question"])
        for item in question_bank()
        if item.get("role") == GENERIC_ROLE
    ]


def validate() -> List[str]:
    """启动 / 测试时校验技能包数据，返回问题列表（空列表表示正常）。"""
    problems: List[str] = []
    packs = roles()
    if GENERIC_ROLE not in packs:
        problems.append(f"roles.json 缺少兜底岗位「{GENERIC_ROLE}」")
    for name, pack in packs.items():
        if not isinstance(pack, dict):
            problems.append(f"roles.json 岗位 {name} 不是对象")
            continue
        raw_weights = pack.get("weights")
        if not isinstance(raw_weights, dict):
            problems.append(f"岗位 {name} 缺少 weights")
            continue
        missing = [dim for dim in DIMENSIONS if dim not in raw_weights]
        if missing:
            problems.append(f"岗位 {name} 缺少权重维度：{'、'.join(missing)}")
        try:
            total = sum(int(raw_weights.get(dim, 0)) for dim in DIMENSIONS)
        except (TypeError, ValueError):
            total = -1
        if total != 100:
            problems.append(f"岗位 {name} 权重合计应为 100，当前为 {total}")
        if not pack.get("focus"):
            problems.append(f"岗位 {name} 缺少 focus")
    guides = strategies()
    for key, label in (("interview_types", "面试类型"), ("levels", "级别")):
        section = guides.get(key)
        if not isinstance(section, dict) or not section:
            problems.append(f"strategies.json 缺少 {label} 配置")
    questions = question_bank()
    if not questions:
        problems.append("question_bank.json 题库为空")
    bank_roles = {item.get("role") for item in questions}
    for name in packs:
        if name not in bank_roles:
            problems.append(f"question_bank.json 缺少岗位 {name} 的题目")
    return problems


def role_focus_map() -> Dict[str, List[str]]:
    """岗位 → 考察重点列表（供 /api/presets 展示）。"""
    result: Dict[str, List[str]] = {}
    for name, pack in roles().items():
        result[name] = [str(item) for item in (pack.get("focus") or [])]
    return result


def interview_type_guides() -> Dict[str, str]:
    guides = strategies().get("interview_types") or {}
    return {name: str(pack.get("guidance") or "") for name, pack in guides.items()}


def level_guides() -> Dict[str, str]:
    guides = strategies().get("levels") or {}
    return {name: str(guide) for name, guide in guides.items()}
