"""登录认证：令牌签发/撤销、HttpOnly Cookie 读写与 FastAPI 当前用户依赖。"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, Request, Response

from . import config, security, store

SESSION_COOKIE_NAME = "ic_session"
TOKEN_TTL_SECONDS = 7 * 24 * 3600


def extract_token(request: Request) -> Optional[str]:
    """优先从 Cookie 读取登录令牌，其次支持 Authorization: Bearer（API 客户端）。"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        return token.strip() or None
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        token = header[7:].strip()
        return token or None
    return None


def resolve_user(request: Request) -> Optional[Dict[str, Any]]:
    token = extract_token(request)
    if not token:
        return None
    return store.get_user_by_token(security.hash_token(token))


def get_current_user(request: Request) -> Dict[str, Any]:
    """认证依赖：未登录或令牌失效返回 401。"""
    user = resolve_user(request)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="请先登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_optional_user(request: Request) -> Optional[Dict[str, Any]]:
    """可选认证依赖：用于健康检查等公开接口按登录态返回个性化配置。"""
    return resolve_user(request)


def issue_token(user_id: str) -> Tuple[str, int]:
    """签发登录令牌并写入数据库（存哈希），返回 (明文 token, 有效期秒数)。"""
    token = security.generate_token()
    expires_at = store.now() + timedelta(seconds=TOKEN_TTL_SECONDS)
    store.create_auth_token(user_id, security.hash_token(token), expires_at)
    return token, TOKEN_TTL_SECONDS


def set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=TOKEN_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=config.cookie_secure(),
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
