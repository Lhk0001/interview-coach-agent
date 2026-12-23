"""数据库引擎与事务管理（MySQL 8 + SQLAlchemy 2.0）。"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError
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
        _engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=1800,
            future=True,
        )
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


def _migrate_schema(engine: Engine) -> None:
    """兼容旧库：sessions 表缺少 user_id 时补充列/索引/外键（历史会话保持不可见）。"""
    inspector = inspect(engine)
    if "sessions" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("sessions")}
    if "user_id" in columns:
        return
    logger.warning(
        "检测到旧版 sessions 表缺少 user_id，执行兼容迁移（历史会话将对所有用户不可见）"
    )
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE sessions ADD COLUMN user_id VARCHAR(32) NULL"))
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


def init_db(*, drop_all: bool = False) -> None:
    """建表（可选先删除重建），并对旧库做兼容迁移。连接失败抛 RuntimeError。"""
    engine = get_engine()
    try:
        if drop_all:
            Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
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
