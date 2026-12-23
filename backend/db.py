"""数据库引擎与事务管理（MySQL 8 + SQLAlchemy 2.0）。"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from . import config
from .models import Base

_engine: Optional[Engine] = None
_engine_url: Optional[str] = None
_session_factory: Optional[sessionmaker] = None


def get_engine() -> Engine:
    """按当前 DATABASE_URL 返回引擎；URL 变化时自动重建（便于测试隔离）。"""
    global _engine, _engine_url, _session_factory
    url = config.database_url()
    if _engine is None or _engine_url != url:
        if _engine is not None:
            _engine.dispose()
        _engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=1800,
            future=True,
        )
        _engine_url = url
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def reset_engine() -> None:
    """释放当前引擎（切换配置或测试结束时调用）。"""
    global _engine, _engine_url, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _engine_url = None
    _session_factory = None


def safe_database_url() -> str:
    """隐藏密码后的连接串，用于日志与报错提示。"""
    try:
        return make_url(config.database_url()).render_as_string(hide_password=True)
    except Exception:
        return "<DATABASE_URL>"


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
        return True
    except Exception:
        return False
    finally:
        engine.dispose()


def init_db(*, drop_all: bool = False) -> None:
    """建表（可选先删除重建）。连接失败时抛出带中文提示的 RuntimeError。"""
    engine = get_engine()
    try:
        if drop_all:
            Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
    except OperationalError as exc:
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
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
