"""只验证本地密码与 JWT 工具，不接入登录流程。"""

from datetime import UTC, datetime, timedelta

import pytest
from jose import JWTError, jwt
from pydantic import SecretStr

from app.core.config import settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_and_bcrypt_byte_limit():
    password_hash = hash_password("测试密码")
    assert verify_password("测试密码", password_hash)
    assert not verify_password("错误密码", password_hash)
    assert not verify_password("测试密码", "无效散列")
    assert not verify_password("字" * 25, password_hash)
    with pytest.raises(ValueError, match="72"):
        hash_password("字" * 25)


def test_jwt_requires_configured_secret(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", SecretStr(""))
    with pytest.raises(ValueError, match="SECRET_KEY"):
        create_access_token("1")


def test_jwt_verifies_identity_signature_and_expiry(monkeypatch):
    secret = "仅用于单元测试的随机密钥占位值" * 3
    monkeypatch.setattr(settings, "secret_key", SecretStr(secret))
    token = create_access_token("1")
    assert decode_access_token(token)["sub"] == "1"
    expired = jwt.encode(
        {"sub": "1", "iat": datetime.now(UTC), "exp": datetime.now(UTC) - timedelta(seconds=10)},
        secret,
        algorithm="HS256",
    )
    with pytest.raises(JWTError):
        decode_access_token(expired)
    monkeypatch.setattr(settings, "secret_key", SecretStr("另一把测试密钥" * 8))
    with pytest.raises(JWTError):
        decode_access_token(token)
