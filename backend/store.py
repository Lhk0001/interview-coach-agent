"""SQLite 持久化：会话、消息、评估与报告。"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR") or (ROOT_DIR / "data"))
DB_PATH = DATA_DIR / "interview.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    job_role TEXT NOT NULL,
    level TEXT NOT NULL,
    interview_type TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    max_questions INTEGER NOT NULL,
    resume_text TEXT NOT NULL DEFAULT '',
    jd_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'created',
    current_index INTEGER NOT NULL DEFAULT 0,
    followup_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    msg_type TEXT NOT NULL,
    content TEXT NOT NULL,
    question_index INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS evaluations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    question_index INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    question TEXT NOT NULL DEFAULT '',
    answer TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 0,
    dimensions TEXT NOT NULL DEFAULT '{}',
    strengths TEXT NOT NULL DEFAULT '[]',
    weaknesses TEXT NOT NULL DEFAULT '[]',
    reference_answer TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL DEFAULT 'pass',
    created_at TEXT NOT NULL,
    UNIQUE (session_id, question_index),
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    session_id TEXT PRIMARY KEY,
    overall_score REAL NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    dimensions TEXT NOT NULL DEFAULT '{}',
    strengths TEXT NOT NULL DEFAULT '[]',
    weaknesses TEXT NOT NULL DEFAULT '[]',
    suggestions TEXT NOT NULL DEFAULT '[]',
    question_summaries TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
"""

_SESSION_FIELDS = {
    "title",
    "job_role",
    "level",
    "interview_type",
    "difficulty",
    "max_questions",
    "resume_text",
    "jd_text",
    "status",
    "current_index",
    "followup_count",
}


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _loads(text: Any, default: Any) -> Any:
    try:
        return json.loads(text) if text else default
    except (TypeError, json.JSONDecodeError):
        return default


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


# ----------------------------- sessions -----------------------------


def create_session(data: Dict[str, Any]) -> Dict[str, Any]:
    sid = uuid.uuid4().hex[:12]
    ts = now()
    title = data.get("title") or f"{data['job_role']} · {data['interview_type']}"
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions
                (id, title, job_role, level, interview_type, difficulty, max_questions,
                 resume_text, jd_text, status, current_index, followup_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                sid,
                title,
                data["job_role"],
                data["level"],
                data["interview_type"],
                data["difficulty"],
                int(data["max_questions"]),
                data.get("resume_text") or "",
                data.get("jd_text") or "",
                data.get("status") or "created",
                ts,
                ts,
            ),
        )
    return get_session(sid)  # type: ignore[return-value]


def get_session(session_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row) if row else None


def list_sessions(limit: int = 50) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(row) for row in rows]


def update_session(session_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    updates = {k: v for k, v in fields.items() if k in _SESSION_FIELDS}
    if updates:
        updates["updated_at"] = now()
        clause = ", ".join(f"{key} = ?" for key in updates)
        with _connect() as conn:
            conn.execute(
                f"UPDATE sessions SET {clause} WHERE id = ?",
                (*updates.values(), session_id),
            )
    return get_session(session_id)


def delete_session(session_id: str) -> bool:
    with _connect() as conn:
        exists = conn.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not exists:
            return False
        for table in ("reports", "evaluations", "messages"):
            conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    return True


# ----------------------------- messages -----------------------------


def _message(row: sqlite3.Row) -> Dict[str, Any]:
    return dict(row)


def add_message(
    session_id: str,
    role: str,
    content: str,
    msg_type: str = "text",
    question_index: int = 0,
) -> Dict[str, Any]:
    ts = now()
    with _connect() as conn:
        cur = conn.execute(
            """INSERT INTO messages (session_id, role, msg_type, content, question_index, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (session_id, role, msg_type, content, int(question_index), ts),
        )
        mid = cur.lastrowid
        conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (ts, session_id))
    return get_message(int(mid))  # type: ignore[arg-type]


def get_message(message_id: int) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    return _message(row) if row else None


def delete_message(message_id: int) -> None:
    with _connect() as conn:
        conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))


def list_messages(session_id: str) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC", (session_id,)
        ).fetchall()
    return [_message(row) for row in rows]


# ---------------------------- evaluations ----------------------------


def _evaluation(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    data["dimensions"] = _loads(data.get("dimensions"), {})
    data["strengths"] = _loads(data.get("strengths"), [])
    data["weaknesses"] = _loads(data.get("weaknesses"), [])
    return data


def save_evaluation(
    session_id: str,
    question_index: int,
    message_id: int,
    question: str,
    answer: str,
    evaluation: Dict[str, Any],
) -> Dict[str, Any]:
    ts = now()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO evaluations
                (session_id, question_index, message_id, question, answer, score,
                 dimensions, strengths, weaknesses, reference_answer, verdict, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id, question_index) DO UPDATE SET
                message_id = excluded.message_id,
                question = excluded.question,
                answer = excluded.answer,
                score = excluded.score,
                dimensions = excluded.dimensions,
                strengths = excluded.strengths,
                weaknesses = excluded.weaknesses,
                reference_answer = excluded.reference_answer,
                verdict = excluded.verdict,
                created_at = excluded.created_at
            """,
            (
                session_id,
                int(question_index),
                int(message_id),
                question or "",
                answer or "",
                float(evaluation.get("score", 0)),
                json.dumps(evaluation.get("dimensions") or {}, ensure_ascii=False),
                json.dumps(evaluation.get("strengths") or [], ensure_ascii=False),
                json.dumps(evaluation.get("weaknesses") or [], ensure_ascii=False),
                evaluation.get("reference_answer") or "",
                evaluation.get("verdict") or "pass",
                ts,
            ),
        )
    return get_evaluation(session_id, question_index)  # type: ignore[return-value]


def get_evaluation(session_id: str, question_index: int) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM evaluations WHERE session_id = ? AND question_index = ?",
            (session_id, int(question_index)),
        ).fetchone()
    return _evaluation(row) if row else None


def list_evaluations(session_id: str) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM evaluations WHERE session_id = ? ORDER BY question_index ASC",
            (session_id,),
        ).fetchall()
    return [_evaluation(row) for row in rows]


# ------------------------------ reports ------------------------------


def _report(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    data["dimensions"] = _loads(data.get("dimensions"), {})
    data["strengths"] = _loads(data.get("strengths"), [])
    data["weaknesses"] = _loads(data.get("weaknesses"), [])
    data["suggestions"] = _loads(data.get("suggestions"), [])
    data["question_summaries"] = _loads(data.get("question_summaries"), [])
    return data


def save_report(session_id: str, report: Dict[str, Any]) -> Dict[str, Any]:
    ts = now()
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO reports
                (session_id, overall_score, summary, dimensions, strengths, weaknesses,
                 suggestions, question_summaries, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                float(report.get("overall_score", 0)),
                report.get("summary") or "",
                json.dumps(report.get("dimensions") or {}, ensure_ascii=False),
                json.dumps(report.get("strengths") or [], ensure_ascii=False),
                json.dumps(report.get("weaknesses") or [], ensure_ascii=False),
                json.dumps(report.get("suggestions") or [], ensure_ascii=False),
                json.dumps(report.get("question_summaries") or [], ensure_ascii=False),
                ts,
            ),
        )
    return get_report(session_id)  # type: ignore[return-value]


def get_report(session_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM reports WHERE session_id = ?", (session_id,)).fetchone()
    return _report(row) if row else None


# ------------------------------ 聚合读 ------------------------------


def get_session_detail(session_id: str) -> Optional[Dict[str, Any]]:
    session = get_session(session_id)
    if not session:
        return None
    return {
        "session": session,
        "messages": list_messages(session_id),
        "evaluations": list_evaluations(session_id),
        "report": get_report(session_id),
        "progress": {
            "current": int(session["current_index"]),
            "total": int(session["max_questions"]),
            "followup_count": int(session["followup_count"]),
        },
    }
