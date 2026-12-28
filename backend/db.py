"""数据库引擎与事务管理（MySQL 8 + SQLAlchemy 2.0）。"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from . import config
from .models import Base

logger = logging.getLogger(__name__)

_engine: Optional[Engine] = None
_engine_url: Optional[str] = None
_session_factory: Optional[sessionmaker] = None


def get_engine() -> Engine:
    """按当前 DATABASE_URL 返回引擎；URL 变化时自动重建（便于测试隔离）。"""
    global _engine, _engine_url, _session_factory
    url = config.database_url()
    if _engine is None or _engine_url != url:
        if _engine is not None:
            logger.info(
                "DATABASE_URL 发生变化，重建数据库引擎",
                extra={"database_url": _masked_url(url)},
            )
            _engine.dispose()
        engine_kwargs: dict = {
            "pool_pre_ping": True,
            "pool_recycle": 1800,
            "future": True,
        }
        # 连接池调大（默认 5+10 太小）：SQLite 使用独立池实现，不接受 pool_size
        if not url.startswith("sqlite"):
            engine_kwargs["pool_size"] = config.db_pool_size()
            engine_kwargs["max_overflow"] = config.db_max_overflow()
        _engine = create_engine(url, **engine_kwargs)
        _engine_url = url
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
        logger.info("数据库引擎已创建", extra={"database_url": _masked_url(url)})
    return _engine


def reset_engine() -> None:
    """释放当前引擎（切换配置或测试结束时调用）。"""
    global _engine, _engine_url, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _engine_url = None
    _session_factory = None


def _masked_url(url: str) -> str:
    """隐藏连接串中的密码。"""
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:
        return "<DATABASE_URL>"


def safe_database_url() -> str:
    """隐藏密码后的连接串，用于日志与报错提示。"""
    return _masked_url(config.database_url())


def ensure_database() -> bool:
    """确保目标数据库存在。

    有 CREATE 权限时自动建库（utf8mb4）；账号无权限时静默返回 False，
    由调用方后续建表操作给出明确错误（或用户预先手工建库）。
    """
    url = make_url(config.database_url())
    database = url.database
    if not database:
        return False
    engine = create_engine(url.set(database=None), pool_pre_ping=True, future=True)
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{database}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
        logger.debug("数据库已就绪", extra={"database": database})
        return True
    except Exception as exc:
        logger.debug(
            "自动建库未成功，当前账号可能没有 CREATE DATABASE 权限",
            extra={"database": database, "error": f"{type(exc).__name__}: {exc}"},
        )
        return False
    finally:
        engine.dispose()


def _add_column(engine: Engine, table: str, column: str, ddl: str) -> None:
    """为旧表补列；并发建表 / 多 worker 同时迁移时容忍「列已存在」。"""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN {ddl}"))
        logger.info("数据库表补充列", extra={"table": table, "column": column})
    except Exception as exc:
        logger.warning(
            "数据库表补充列失败（可能已存在）",
            extra={"table": table, "column": column, "error": f"{type(exc).__name__}: {exc}"},
        )


def _migrate_schema(engine: Engine) -> None:
    """兼容旧库：补齐 sessions 的历史列（user_id、简历 / JD 来源字段）与 resumes.kind，不破坏已有数据。"""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "resumes" in tables:
        resume_columns = {column["name"] for column in inspector.get_columns("resumes")}
        if "kind" not in resume_columns:
            # 旧库中的简历记录默认归为 resume 类型，历史 JD 下载通过 kind 区分
            _add_column(
                engine, "resumes", "kind", "kind VARCHAR(16) NOT NULL DEFAULT 'resume'"
            )
    if "sessions" not in tables:
        return
    columns = {column["name"] for column in inspector.get_columns("sessions")}
    if "user_id" not in columns:
        logger.warning(
            "检测到旧版 sessions 表缺少 user_id，执行兼容迁移（历史会话将对所有用户不可见）"
        )
        _add_column(engine, "sessions", "user_id", "user_id VARCHAR(32) NULL")
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE INDEX ix_sessions_user_id ON sessions (user_id)"))
        except Exception as exc:
            logger.warning(
                "创建 sessions.user_id 索引失败",
                extra={"error": f"{type(exc).__name__}: {exc}"},
            )
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE sessions ADD CONSTRAINT fk_sessions_user_id "
                        "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE"
                    )
                )
        except Exception as exc:
            logger.warning(
                "创建 sessions.user_id 外键失败",
                extra={"error": f"{type(exc).__name__}: {exc}"},
            )
        columns.add("user_id")
    for column, ddl in (
        ("resume_id", "resume_id VARCHAR(32) NULL"),
        ("resume_version", "resume_version INT NULL"),
        ("resume_name", "resume_name VARCHAR(200) NULL"),
        ("jd_id", "jd_id VARCHAR(32) NULL"),
        ("jd_version", "jd_version INT NULL"),
        ("jd_name", "jd_name VARCHAR(200) NULL"),
    ):
        if column not in columns:
            _add_column(engine, "sessions", column, ddl)


def _is_table_exists_error(exc: Exception) -> bool:
    """MySQL 1050（表已存在）/ 1061（索引名重复）：多 worker 同时首次建表时的竞态。"""
    orig = getattr(exc, "orig", exc)
    args = getattr(orig, "args", ())
    return bool(args) and args[0] in (1050, 1061)


def init_db(*, drop_all: bool = False) -> None:
    """建表（可选先删除重建），并对旧库做兼容迁移。连接失败抛 RuntimeError。"""
    engine = get_engine()
    try:
        if drop_all:
            Base.metadata.drop_all(bind=engine)
        try:
            Base.metadata.create_all(bind=engine)
        except SQLAlchemyError as exc:
            # 多个 uvicorn worker 同时首次启动时，另一个进程可能已抢先建好表
            if not _is_table_exists_error(exc):
                raise
            logger.info("建表已由其他进程完成，跳过", extra={"error": str(exc)})
        _migrate_schema(engine)
    except OperationalError as exc:
        logger.error(
            "无法连接 MySQL",
            extra={
                "database_url": safe_database_url(),
                "error": str(getattr(exc, "orig", exc)),
            },
        )
        raise RuntimeError(
            "无法连接 MySQL：请确认 MySQL 服务已启动且 DATABASE_URL 配置正确"
            f"（当前：{safe_database_url()}）。"
            "可先执行 docker compose up -d mysql，或修改 .env 中的 DATABASE_URL 后重试。"
            f" 原始错误：{getattr(exc, 'orig', exc)}"
        ) from exc


@contextmanager
def session_scope() -> Iterator[Session]:
    """事务上下文：正常提交、异常回滚、最终关闭连接。"""
    get_engine()
    factory = _session_factory
    if factory is None:  # pragma: no cover - get_engine 后必不为 None
        raise RuntimeError("数据库尚未初始化")
    session = factory()
    try:
        yield session
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.warning(
            "数据库事务异常，已回滚",
            extra={"error": f"{type(exc).__name__}: {exc}"},
        )
        raise
    finally:
        session.close()
