"""密码散列与 JWT 签发、校验工具。"""

from datetime import UTC, datetime, timedelta
from typing import Any

from jose import jwt
from passlib.context import CryptContext

from app.core.config import settings

password_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__truncate_error=True)
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    """明确拒绝空密码或超过 bcrypt 72 字节上限的密码，避免静默截断。"""
    if not password or len(password.encode("utf-8")) > 72:
        raise ValueError("密码须为 1 至 72 个 UTF-8 字节")
    return password_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """无效散列或超长输入均验证失败。"""
    if not password or len(password.encode("utf-8")) > 72:
        return False
    try:
        return password_context.verify(password, password_hash)
    except (ValueError, TypeError):
        return False


def _signing_key() -> str:
    """不提供可误用于生产环境的内置签名密钥。"""
    key = settings.secret_key.get_secret_value()
    if len(key.encode("utf-8")) < 32:
        raise ValueError("请通过 SECRET_KEY 配置至少 32 字节的随机签名密钥")
    return key


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    """签发仅包含身份与时间的令牌，不接收可覆盖保留字段的任意数据。"""
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    if not subject or lifetime.total_seconds() <= 0:
        raise ValueError("令牌身份不能为空且有效期必须大于零")
    now = datetime.now(UTC)
    claims = {"sub": subject, "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, _signing_key(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """验证签名、算法与必填时间声明；无效令牌由 jose 抛出异常。"""
    return jwt.decode(
        token,
        _signing_key(),
        algorithms=[JWT_ALGORITHM],
        options={"require_sub": True, "require_iat": True, "require_exp": True},
    )
