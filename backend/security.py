"""账号安全工具：密码 scrypt 哈希校验、登录令牌生成与哈希（仅标准库）。"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-\u4e00-\u9fa5]{2,32}$")
PASSWORD_MIN_LENGTH = 6
PASSWORD_MAX_LENGTH = 72


def validate_username(username: str) -> str:
    """校验并返回规范化用户名；不合法抛 ValueError。"""
    value = (username or "").strip()
    if not value:
        raise ValueError("用户名不能为空")
    if not USERNAME_PATTERN.match(value):
        raise ValueError("用户名需为 2~32 位中文、字母、数字或 _ . -")
    return value


def validate_password(password: str) -> str:
    value = password or ""
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"密码长度至少 {PASSWORD_MIN_LENGTH} 位")
    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"密码长度不能超过 {PASSWORD_MAX_LENGTH} 位")
    return value


def hash_password(password: str) -> str:
    """scrypt 加盐哈希：格式 scrypt$n$r$p$salt_hex$hash_hex。"""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """常量时间比较密码哈希；哈希格式异常时返回 False。"""
    try:
        scheme, n_raw, r_raw, p_raw, salt_hex, hash_hex = str(stored).split("$")
        if scheme != "scrypt":
            return False
        expected = bytes.fromhex(hash_hex)
        digest = hashlib.scrypt(
            (password or "").encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n_raw),
            r=int(r_raw),
            p=int(p_raw),
            dklen=len(expected),
        )
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def generate_token() -> str:
    """生成随机登录令牌（仅返回给客户端，数据库只存哈希）。"""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()
