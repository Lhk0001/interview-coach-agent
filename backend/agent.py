"""面试陪练 Agent 核心：状态机编排、追问策略、评估与报告生成。"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import prompts, skills, store, tools
from .llm import LLMClient, LLMError, build_llm

logger = logging.getLogger(__name__)

MAX_FOLLOWUPS = prompts.MAX_FOLLOWUPS


class AgentError(RuntimeError):
    """业务异常，status_code 供 HTTP 层直接映射。"""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _chunk_text(text: str, size: int = 2) -> Iterator[str]:
    """把文本按小块切分，用于模拟流式打字机输出。"""
    for index in range(0, len(text), size):
        yield text[index : index + size]


def _parse_score(value: Any) -> Optional[float]:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return round(max(0.0, min(100.0, num)), 1)


def _clamp_score(value: Any, default: float = 60.0) -> float:
    parsed = _parse_score(value)
    return default if parsed is None else parsed


def _str_list(value: Any, limit: int = 5) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    items = [str(item).strip() for item in value if str(item).strip()]
    return items[:limit]


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


class InterviewAgent:
    """面试陪练 Agent。

    一轮问答的编排：
    1. 保存候选人回答；
    2. 生成评估（打分 + 亮点/不足/参考要点 + 是否追问）；
    3. 若判定追问且追问次数未用尽 -> 输出追问，题号不变；
       否则 -> 进入下一题；若已达题量上限 -> 生成复盘报告并结束。
    """

    def __init__(self, llm: Optional[LLMClient] = None) -> None:
        self.llm = llm or build_llm()
        store.init_db()

    # ============================ 对外能力 ============================

    def create_session(self, payload: Dict[str, Any], user_id: str) -> Dict[str, Any]:
        session = store.create_session(payload, user_id)
        sid = session["id"]
        logger.info(
            "创建面试会话",
            extra={
                "user_id": user_id,
                "session_id": sid,
                "job_role": session["job_role"],
                "level": session["level"],
                "interview_type": session["interview_type"],
                "difficulty": session["difficulty"],
                "max_questions": session["max_questions"],
                "llm_mode": "mock" if self.llm.mock else "api",
            },
        )
        try:
            if self.llm.mock:
                opening, question = self._mock_start(session)
            else:
                data = tools.chat_json_with_tools(
                    self.llm,
                    prompts.build_start_messages(session, tool_hint=tools.prompt_hint()),
                    temperature=0.8,
                    max_tokens=800,
                    log_extra={"user_id": user_id, "session_id": sid, "stage": "start"},
                )
                opening = _text(data.get("opening")) or (
                    f"你好，欢迎参加本次「{session['job_role']}」"
                    f"{session['interview_type']}模拟面试。"
                )
                question = _text(data.get("first_question")) or _text(data.get("question"))
                if not question:
                    raise LLMError("模型未返回第一道面试题")
        except LLMError as exc:
            store.delete_session(sid, user_id)
            logger.error(
                "生成开场失败，已回滚会话",
                extra={"user_id": user_id, "session_id": sid, "error": str(exc)},
            )
            raise AgentError(f"生成开场失败：{exc}", 502) from exc

        store.add_message(sid, "interviewer", opening, "opening", 0)
        store.add_message(sid, "interviewer", question, "question", 1)
        store.update_session(sid, user_id, status="ongoing", current_index=1, followup_count=0)
        logger.info(
            "会话已开始",
            extra={"user_id": user_id, "session_id": sid, "current_index": 1, "followup_count": 0},
        )
        return self._detail_or_error(sid, user_id)

    def answer(self, session_id: str, content: str, user_id: str) -> Dict[str, Any]:
        session = self._require_session(session_id, user_id)
        if session["status"] == "finished":
            raise AgentError("本次面试已结束，请查看报告或重新开始一场。")
        if session["status"] != "ongoing":
            raise AgentError("面试尚未开始。")
        content = (content or "").strip()
        if not content:
            raise AgentError("回答不能为空。")

        q_index = int(session["current_index"])
        followups_used = int(session["followup_count"])
        answer_msg = store.add_message(session_id, "candidate", content, "answer", q_index)
        block = self._question_block(session_id, q_index)
        question_text = self._question_text(block)
        qa_text = self._qa_text(block)

        try:
            if self.llm.mock:
                evaluation = self._mock_evaluation(session, block, followups_used)
            else:
                evaluation = self._llm_evaluation(
                    session, q_index, qa_text, MAX_FOLLOWUPS - followups_used
                )
        except LLMError as exc:
            store.delete_message(answer_msg["id"])
            logger.error(
                "评估失败，已回滚回答消息",
                extra={"session_id": session_id, "question_index": q_index, "error": str(exc)},
            )
            raise AgentError(f"评估失败：{exc}", 502) from exc

        # 追问资格二次校验：次数用尽或没有追问内容时强制进入下一题
        if evaluation["verdict"] == "followup" and (
            followups_used >= MAX_FOLLOWUPS or not evaluation["followup_question"]
        ):
            logger.info(
                "追问次数用尽或缺少追问内容，强制进入下一分支",
                extra={
                    "session_id": session_id,
                    "question_index": q_index,
                    "followups_used": followups_used,
                },
            )
            evaluation["verdict"] = "pass"
            evaluation["followup_question"] = ""

        record = store.save_evaluation(
            session_id, q_index, answer_msg["id"], question_text, content, evaluation
        )

        if evaluation["verdict"] == "followup":
            store.add_message(
                session_id, "interviewer", evaluation["followup_question"], "followup", q_index
            )
            store.update_session(session_id, user_id, followup_count=followups_used + 1)
            action = "followup"
        elif q_index >= int(session["max_questions"]):
            self._finish(session_id, user_id)
            action = "finished"
        else:
            next_index = q_index + 1
            question = self._generate_question(session_id, next_index, user_id)
            store.add_message(session_id, "interviewer", question, "question", next_index)
            store.update_session(session_id, user_id, current_index=next_index, followup_count=0)
            action = "next"

        logger.info(
            "回答已处理",
            extra={
                "user_id": user_id,
                "session_id": session_id,
                "question_index": q_index,
                "score": evaluation["score"],
                "verdict": evaluation["verdict"],
                "action": action,
                "followups_used": followups_used,
                "llm_mode": "mock" if self.llm.mock else "api",
            },
        )
        return {
            "evaluation": record,
            "action": action,
            "detail": self._detail_or_error(session_id, user_id),
        }

    def stream_answer(
        self, session_id: str, content: str, user_id: str
    ) -> Iterator[Dict[str, Any]]:
        """流式处理回答（SSE 用）。

        事件序列：``evaluation``（评估结果）→ 若干 ``delta``（面试官文本分片）→ ``done``
        （最终 action 与完整 detail）。文本在生成完成后落库，保证与非流式 ``answer`` 结果一致。
        """
        session = self._require_session(session_id, user_id)
        if session["status"] == "finished":
            raise AgentError("本次面试已结束，请查看报告或重新开始一场。")
        if session["status"] != "ongoing":
            raise AgentError("面试尚未开始。")
        content = (content or "").strip()
        if not content:
            raise AgentError("回答不能为空。")

        q_index = int(session["current_index"])
        followups_used = int(session["followup_count"])
        answer_msg = store.add_message(session_id, "candidate", content, "answer", q_index)
        block = self._question_block(session_id, q_index)
        question_text = self._question_text(block)
        qa_text = self._qa_text(block)

        try:
            if self.llm.mock:
                evaluation = self._mock_evaluation(session, block, followups_used)
            else:
                evaluation = self._llm_evaluation(
                    session, q_index, qa_text, MAX_FOLLOWUPS - followups_used
                )
        except LLMError as exc:
            store.delete_message(answer_msg["id"])
            logger.error(
                "流式评估失败，已回滚回答消息",
                extra={"session_id": session_id, "question_index": q_index, "error": str(exc)},
            )
            raise AgentError(f"评估失败：{exc}", 502) from exc

        if evaluation["verdict"] == "followup" and (
            followups_used >= MAX_FOLLOWUPS or not evaluation["followup_question"]
        ):
            evaluation["verdict"] = "pass"
            evaluation["followup_question"] = ""

        record = store.save_evaluation(
            session_id, q_index, answer_msg["id"], question_text, content, evaluation
        )
        yield {"type": "evaluation", "data": record}

        if evaluation["verdict"] == "followup":
            text = evaluation["followup_question"]
            action = "followup"
        elif q_index >= int(session["max_questions"]):
            self._finish(session_id, user_id)
            yield {
                "type": "done",
                "action": "finished",
                "detail": self._detail_or_error(session_id, user_id),
            }
            return
        else:
            next_index = q_index + 1
            text = self._generate_question(session_id, next_index, user_id)
            action = "next"

        for piece in _chunk_text(text):
            yield {"type": "delta", "text": piece}

        if action == "followup":
            store.add_message(session_id, "interviewer", text, "followup", q_index)
            store.update_session(session_id, user_id, followup_count=followups_used + 1)
        else:
            store.add_message(session_id, "interviewer", text, "question", q_index + 1)
            store.update_session(session_id, user_id, current_index=q_index + 1, followup_count=0)

        logger.info(
            "流式回答已处理",
            extra={
                "user_id": user_id,
                "session_id": session_id,
                "question_index": q_index,
                "action": action,
                "llm_mode": "mock" if self.llm.mock else "api",
            },
        )
        yield {
            "type": "done",
            "action": action,
            "detail": self._detail_or_error(session_id, user_id),
        }

    def hint(self, session_id: str, user_id: str) -> Dict[str, Any]:
        session = self._require_session(session_id, user_id)
        if session["status"] != "ongoing":
            raise AgentError("当前没有正在进行的题目。")
        q_index = int(session["current_index"])
        block = self._question_block(session_id, q_index)
        question = self._question_text(block)
        qa_text = self._qa_text(block)
        if self.llm.mock:
            hint_text = prompts.MOCK_HINT
        else:
            try:
                data = self.llm.chat_json(
                    prompts.build_hint_messages(session, q_index, question, qa_text),
                    temperature=0.6,
                    max_tokens=500,
                )
            except LLMError as exc:
                raise AgentError(f"生成提示失败：{exc}", 502) from exc
            hint_text = _text(data.get("hint"))
            if not hint_text:
                raise AgentError("模型未返回提示内容。", 502)
        msg = store.add_message(session_id, "system", hint_text, "hint", q_index)
        logger.info(
            "已生成答题提示",
            extra={
                "user_id": user_id,
                "session_id": session_id,
                "question_index": q_index,
                "llm_mode": "mock" if self.llm.mock else "api",
            },
        )
        return {"hint": msg["content"], "detail": self._detail_or_error(session_id, user_id)}

    def skip_question(self, session_id: str, user_id: str) -> Dict[str, Any]:
        session = self._require_session(session_id, user_id)
        if session["status"] != "ongoing":
            raise AgentError("当前没有可以跳过的题目。")
        q_index = int(session["current_index"])
        store.add_message(session_id, "system", f"已跳过第 {q_index} 题", "skip", q_index)
        if q_index >= int(session["max_questions"]):
            self._finish(session_id, user_id)
            action = "finished"
        else:
            next_index = q_index + 1
            question = self._generate_question(session_id, next_index, user_id)
            store.add_message(session_id, "interviewer", question, "question", next_index)
            store.update_session(session_id, user_id, current_index=next_index, followup_count=0)
            action = "next"
        logger.info(
            "已跳过当前题目",
            extra={
                "user_id": user_id,
                "session_id": session_id,
                "question_index": q_index,
                "action": action,
            },
        )
        return {"action": action, "detail": self._detail_or_error(session_id, user_id)}

    def finish(self, session_id: str, user_id: str) -> Dict[str, Any]:
        session = self._require_session(session_id, user_id)
        if session["status"] == "finished" and store.get_report(session_id):
            logger.info(
                "会话已结束，直接返回已有报告",
                extra={"user_id": user_id, "session_id": session_id},
            )
            return {"detail": self._detail_or_error(session_id, user_id)}
        if session["status"] == "created":
            raise AgentError("面试尚未开始，无法生成报告。")
        logger.info("提前结束面试", extra={"user_id": user_id, "session_id": session_id})
        self._finish(session_id, user_id)
        return {"detail": self._detail_or_error(session_id, user_id)}

    def get_detail(self, session_id: str, user_id: str) -> Dict[str, Any]:
        return self._detail_or_error(session_id, user_id)

    # ============================ 内部工具 ============================

    def _require_session(self, session_id: str, user_id: str) -> Dict[str, Any]:
        session = store.get_session(session_id, user_id)
        if not session:
            # 他人会话与不存在统一返回 404，避免泄露他人会话是否存在
            raise AgentError("会话不存在或无权访问。", 404)
        return session

    def _detail_or_error(self, session_id: str, user_id: str) -> Dict[str, Any]:
        detail = store.get_session_detail(session_id, user_id)
        if not detail:
            raise AgentError("会话不存在或无权访问。", 404)
        return detail

    def _question_block(self, session_id: str, q_index: int) -> List[Dict[str, Any]]:
        """当前题目的完整对话片段：题干、追问与候选人回答。"""
        return [
            msg
            for msg in store.list_messages(session_id)
            if int(msg["question_index"]) == q_index
            and msg["msg_type"] in ("question", "followup", "answer")
        ]

    @staticmethod
    def _question_text(block: List[Dict[str, Any]]) -> str:
        for msg in block:
            if msg["msg_type"] == "question":
                return msg["content"]
        return ""

    @staticmethod
    def _qa_text(block: List[Dict[str, Any]]) -> str:
        lines: List[str] = []
        for msg in block:
            if msg["role"] == "interviewer":
                label = "面试官" if msg["msg_type"] == "question" else "面试官（追问）"
            else:
                label = "候选人"
            lines.append(f"{label}：{msg['content']}")
        return "\n".join(lines)

    def _transcript(self, session_id: str, limit: int = 6000) -> str:
        lines: List[str] = []
        for msg in store.list_messages(session_id):
            if msg["msg_type"] in ("opening", "question", "followup", "answer"):
                who = "面试官" if msg["role"] == "interviewer" else "候选人"
                lines.append(f"{who}：{msg['content']}")
        return "\n".join(lines)[-limit:]

    def _generate_question(self, session_id: str, next_index: int, user_id: str) -> str:
        session = self._require_session(session_id, user_id)
        if self.llm.mock:
            return self._mock_question(session, next_index)
        evals = store.list_evaluations(session_id)
        last_eval = evals[-1] if evals else None
        asked = [e["question"] for e in evals if e.get("question")]
        try:
            data = tools.chat_json_with_tools(
                self.llm,
                prompts.build_next_question_messages(
                    session,
                    self._transcript(session_id),
                    asked,
                    last_eval,
                    next_index,
                    tool_hint=tools.prompt_hint(),
                ),
                temperature=0.8,
                max_tokens=600,
                log_extra={"user_id": user_id, "session_id": session_id, "stage": "next_question"},
            )
        except LLMError as exc:
            raise AgentError(f"生成下一题失败：{exc}", 502) from exc
        question = _text(data.get("question"))
        if not question:
            raise AgentError("模型未返回下一道面试题。", 502)
        return question

    # ============================ 评估逻辑 ============================

    def _llm_evaluation(
        self, session: Dict[str, Any], q_index: int, qa_text: str, remaining: int
    ) -> Dict[str, Any]:
        data = self.llm.chat_json(
            prompts.build_eval_messages(session, q_index, qa_text, remaining),
            temperature=0.2,
            max_tokens=1200,
        )
        return self._normalize_evaluation(data, skills.dimension_weights(session["job_role"]))

    @staticmethod
    def _normalize_evaluation(
        data: Dict[str, Any], weights: Optional[Dict[str, int]] = None
    ) -> Dict[str, Any]:
        raw_dims_value = data.get("dimensions")
        raw_dims: Dict[str, Any] = raw_dims_value if isinstance(raw_dims_value, dict) else {}
        dims: Dict[str, Any] = {name: _parse_score(raw_dims.get(name)) for name in prompts.DIMENSIONS}
        score = _parse_score(data.get("score"))
        valid = [value for value in dims.values() if value is not None]
        if score is None:
            weighted = (
                skills.weighted_score(
                    {name: value for name, value in dims.items() if value is not None}, weights
                )
                if weights
                else None
            )
            if weighted is not None:
                score = weighted
            else:
                score = round(sum(valid) / len(valid), 1) if valid else 60.0
        for name in prompts.DIMENSIONS:
            if dims[name] is None:
                dims[name] = score
        verdict = "followup" if str(data.get("verdict", "")).strip().lower() == "followup" else "pass"
        return {
            "score": score,
            "dimensions": dims,
            "strengths": _str_list(data.get("strengths")),
            "weaknesses": _str_list(data.get("weaknesses")),
            "reference_answer": _text(data.get("reference_answer")),
            "verdict": verdict,
            "followup_question": _text(data.get("followup_question")),
        }

    def _mock_evaluation(
        self, session: Dict[str, Any], block: List[Dict[str, Any]], followups_used: int
    ) -> Dict[str, Any]:
        answers = [msg["content"] for msg in block if msg["msg_type"] == "answer"]
        last_answer = answers[-1] if answers else ""
        length = len(last_answer)
        has_digits = bool(re.search(r"\d", last_answer))
        has_structure = any(
            key in last_answer
            for key in ("首先", "其次", "第一", "第二", "1.", "1、", "背景", "结果", "总结", "因为", "所以")
        )

        if length < 12:
            score = 35.0
        else:
            score = (
                55.0
                + min(24.0, length / 6.0)
                + (5.0 if has_digits else 0.0)
                + (4.0 if has_structure else 0.0)
            )
            if followups_used > 0:
                score += 3.0
            score = min(95.0, score)
        score = round(score, 1)

        dims = {
            "专业准确性": round(min(100.0, score - 2.0), 1),
            "逻辑结构": round(min(100.0, score + (2.0 if has_structure else -2.0)), 1),
            "实践深度": round(min(100.0, score + (3.0 if has_digits else -5.0)), 1),
            "表达沟通": round(min(100.0, score + 2.0), 1),
            "岗位匹配": round(min(100.0, score), 1),
        }
        # Mock 模式下也按岗位技能包的维度权重计算综合分，体现不同岗位的评分侧重
        weighted = skills.weighted_score(dims, skills.dimension_weights(session["job_role"]))
        if weighted is not None:
            score = weighted

        strengths: List[str] = []
        weaknesses: List[str] = []
        strengths.append(
            "能够围绕问题展开作答，内容有一定信息量" if length >= 60 else "能够正面回应问题，态度积极"
        )
        if has_structure:
            strengths.append("回答有层次意识，结构较清晰")
        if has_digits:
            strengths.append("能提供数据或具体细节，增强了说服力")
        if length < 50:
            weaknesses.append("回答偏简短，缺少具体细节与案例支撑")
        if not has_digits:
            weaknesses.append("缺少量化结果或具体数据，说服力不足")
        if not has_structure and length >= 50:
            weaknesses.append("建议用分点方式组织回答，突出结论与个人贡献")
        if not weaknesses:
            weaknesses.append("可进一步提炼核心结论，让重点更突出")

        remaining = MAX_FOLLOWUPS - followups_used
        need_followup = remaining > 0 and (length < 50 or (not has_digits and length < 120))
        verdict = "followup" if need_followup else "pass"
        followup_question = ""
        if verdict == "followup":
            followup_question = prompts.MOCK_FOLLOWUPS[followups_used % len(prompts.MOCK_FOLLOWUPS)]

        return {
            "score": score,
            "dimensions": dims,
            "strengths": strengths[:3],
            "weaknesses": weaknesses[:3],
            "reference_answer": prompts.MOCK_REFERENCE,
            "verdict": verdict,
            "followup_question": followup_question,
        }

    # ============================ 报告逻辑 ============================

    def _finish(self, session_id: str, user_id: str) -> None:
        session = self._require_session(session_id, user_id)
        evals = store.list_evaluations(session_id)
        dims = self._aggregate_dimensions(evals)
        overall = (
            round(sum(float(e["score"]) for e in evals) / len(evals), 1) if evals else 0.0
        )
        if self.llm.mock or not evals:
            source = "mock" if self.llm.mock else "local"
            report = self._mock_report(session, evals, dims, overall)
        else:
            try:
                data = self.llm.chat_json(
                    prompts.build_report_messages(
                        session, self._transcript(session_id, limit=7000), self._eval_summary(evals)
                    ),
                    temperature=0.4,
                    max_tokens=2000,
                )
                report = self._normalize_report(data, evals, dims, overall)
                source = "llm"
            except LLMError as exc:
                # 报告生成失败时的兜底，保证面试能正常收尾
                report = self._mock_report(session, evals, dims, overall)
                report["summary"] = (
                    f"{report['summary']}（说明：模型生成报告失败，已使用本地规则兜底：{exc}）"
                )
                source = "fallback"
                logger.warning(
                    "报告生成失败，已使用本地规则兜底",
                    extra={"user_id": user_id, "session_id": session_id, "error": str(exc)},
                    exc_info=True,
                )
        store.save_report(session_id, report)
        store.update_session(session_id, user_id, status="finished")
        logger.info(
            "复盘报告已生成",
            extra={
                "user_id": user_id,
                "session_id": session_id,
                "overall_score": report["overall_score"],
                "evaluations": len(evals),
                "source": source,
            },
        )

    @staticmethod
    def _aggregate_dimensions(evals: List[Dict[str, Any]]) -> Dict[str, float]:
        result: Dict[str, float] = {}
        for name in prompts.DIMENSIONS:
            values = [
                float((e.get("dimensions") or {}).get(name, 0.0))
                for e in evals
                if (e.get("dimensions") or {}).get(name) is not None
            ]
            result[name] = round(sum(values) / len(values), 1) if values else 0.0
        return result

    @staticmethod
    def _eval_summary(evals: List[Dict[str, Any]]) -> str:
        lines: List[str] = []
        for e in evals:
            dims = "、".join(f"{k}{v}" for k, v in (e.get("dimensions") or {}).items())
            lines.append(
                f"第{e['question_index']}题：{e['question']}\n"
                f"  得分：{e['score']}（{dims}）\n"
                f"  亮点：{'；'.join(e.get('strengths') or []) or '无'}\n"
                f"  不足：{'；'.join(e.get('weaknesses') or []) or '无'}"
            )
        return "\n".join(lines) or "（暂无评估记录）"

    def _normalize_report(
        self,
        data: Dict[str, Any],
        evals: List[Dict[str, Any]],
        dims: Dict[str, float],
        overall: float,
    ) -> Dict[str, Any]:
        strengths = _str_list(data.get("strengths"), limit=4) or ["整体表现达到基本要求"]
        weaknesses = _str_list(data.get("weaknesses"), limit=4) or ["部分回答缺少细节与数据支撑"]
        suggestions = _str_list(data.get("suggestions"), limit=6) or [
            "回答时先给结论，再用 2~3 个要点展开。",
            "为每段核心经历准备 STAR 案例，并补充量化结果。",
        ]
        summary = _text(data.get("summary")) or f"本次面试共完成 {len(evals)} 道题，综合得分 {overall} 分。"

        by_index: Dict[int, Dict[str, Any]] = {}
        raw_summaries = data.get("question_summaries")
        if isinstance(raw_summaries, list):
            for item in raw_summaries:
                if not isinstance(item, dict):
                    continue
                raw_index = item.get("index")
                if raw_index is None:
                    continue
                try:
                    by_index[int(raw_index)] = item
                except (TypeError, ValueError):
                    continue

        summaries: List[Dict[str, Any]] = []
        for e in evals:
            idx = int(e["question_index"])
            comment = _text(by_index.get(idx, {}).get("comment")) or (
                "；".join((e.get("weaknesses") or [])[:1]) or "回答完整"
            )
            summaries.append(
                {"index": idx, "question": e["question"], "score": e["score"], "comment": comment}
            )
        return {
            "overall_score": overall,
            "summary": summary,
            "dimensions": dims,
            "strengths": strengths,
            "weaknesses": weaknesses,
            "suggestions": suggestions,
            "question_summaries": summaries,
        }

    def _mock_report(
        self,
        session: Dict[str, Any],
        evals: List[Dict[str, Any]],
        dims: Dict[str, float],
        overall: float,
    ) -> Dict[str, Any]:
        n = len(evals)
        role = session["job_role"]
        if n == 0:
            summary = (
                f"本次「{role}」面试没有完成任何题目，暂时无法给出有效评估。"
                "建议重新开始一场面试并完整作答。"
            )
        elif overall >= 85:
            summary = (
                f"本次「{role} · {session['interview_type']}」模拟面试共完成 {n} 道题，"
                f"综合得分 {overall} 分，表现优秀。回答整体准确、有细节支撑，已达到较高水平，"
                "建议继续保持，同时在表达的简洁度与重点提炼上继续打磨。"
            )
        elif overall >= 70:
            summary = (
                f"本次「{role} · {session['interview_type']}」模拟面试共完成 {n} 道题，"
                f"综合得分 {overall} 分，整体表现良好。核心问题基本能抓住要点，"
                "但在案例深度和量化结果支撑上仍有提升空间。"
            )
        elif overall >= 55:
            summary = (
                f"本次「{role} · {session['interview_type']}」模拟面试共完成 {n} 道题，"
                f"综合得分 {overall} 分，基础尚可但表现不够稳定。"
                "部分回答偏简短或缺少结构，建议围绕薄弱维度重点练习。"
            )
        else:
            summary = (
                f"本次「{role} · {session['interview_type']}」模拟面试共完成 {n} 道题，"
                f"综合得分 {overall} 分，目前与岗位要求还有明显差距。"
                "建议先梳理岗位核心考点，再用 STAR 结构准备典型案例后重新练习。"
            )

        strengths: List[str] = []
        weaknesses: List[str] = []
        for e in evals:
            for s in e.get("strengths") or []:
                if s not in strengths:
                    strengths.append(s)
            for w in e.get("weaknesses") or []:
                if w not in weaknesses:
                    weaknesses.append(w)
        strengths = strengths[:3] or ["有作答意愿，能够配合完成面试流程"]
        weaknesses = weaknesses[:3] or ["暂未发现明显问题，建议增加更具挑战性的题目"]

        suggestions = [
            "回答时先给结论，再用 2~3 个要点展开，控制单题在 2 分钟内。",
            "为核心经历准备 2~3 个 STAR 案例，尽量补充量化结果（数据、收益、耗时变化）。",
        ]
        if any(v > 0 for v in dims.values()):
            weak_dim = min(dims, key=lambda k: dims[k])
            suggestions.append(
                f"「{weak_dim}」是本次最薄弱的维度（{dims[weak_dim]} 分），建议针对该维度做专项复盘和练习。"
            )
        suggestions.append("结合岗位 JD 梳理高频考点，用自己的话复述每个要点并举一反三。")

        summaries: List[Dict[str, Any]] = []
        for e in evals:
            comment = (
                "；".join((e.get("weaknesses") or [])[:1])
                or "；".join((e.get("strengths") or [])[:1])
                or "回答完整"
            )
            summaries.append(
                {
                    "index": int(e["question_index"]),
                    "question": e["question"],
                    "score": e["score"],
                    "comment": comment,
                }
            )
        return {
            "overall_score": overall,
            "summary": summary,
            "dimensions": dims,
            "strengths": strengths,
            "weaknesses": weaknesses,
            "suggestions": suggestions[:5],
            "question_summaries": summaries,
        }

    # ============================ Mock 出题 ============================

    def _mock_question(self, session: Dict[str, Any], index: int) -> str:
        bank = prompts.mock_questions_for(session["job_role"])
        if index <= len(bank):
            return bank[index - 1]
        return prompts.MOCK_GENERIC[(index - len(bank) - 1) % len(prompts.MOCK_GENERIC)]

    def _mock_start(self, session: Dict[str, Any]) -> Tuple[str, str]:
        opening = (
            f"你好，欢迎参加本次「{session['job_role']}」{session['interview_type']}模拟面试。"
            f"本轮共 {session['max_questions']} 道题，我会根据你的回答适当追问，请放轻松，按真实想法作答即可。"
        )
        return opening, self._mock_question(session, 1)
