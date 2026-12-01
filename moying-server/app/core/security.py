"""密码、JWT、Refresh Token 和应用级密钥加密。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError

_PASSWORD_HASHER = PasswordHasher()


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_refresh_token() -> str:
    """Refresh Token 使用高熵随机值，不在客户端保存任何可解密密文。"""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    user_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    current = now or datetime.now(UTC)
    config = settings or get_settings()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(current.timestamp()),
        "exp": int((current + timedelta(minutes=config.access_token_expire_minutes)).timestamp()),
        "iss": config.access_token_issuer,
        "aud": config.access_token_audience,
    }
    return jwt.encode(payload, config.secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    config = settings or get_settings()
    try:
        payload = jwt.decode(
            token,
            config.secret_key,
            algorithms=["HS256"],
            audience=config.access_token_audience,
            issuer=config.access_token_issuer,
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Access Token 无效或已过期") from exc
    if payload.get("type") != "access" or not payload.get("sub"):
        raise AuthenticationError("Access Token 类型无效")
    return payload


def derive_fernet_key(encryption_key: str) -> bytes:
    """把部署密钥稳定派生为 Fernet 所需的 32 字节 urlsafe key。"""
    digest = hashlib.sha256(encryption_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_secret(value: str, settings: Settings | None = None) -> str:
    config = settings or get_settings()
    return (
        Fernet(derive_fernet_key(config.encryption_key))
        .encrypt(value.encode("utf-8"))
        .decode("ascii")
    )


def decrypt_secret(ciphertext: str, settings: Settings | None = None) -> str:
    config = settings or get_settings()
    try:
        return (
            Fernet(derive_fernet_key(config.encryption_key))
            .decrypt(ciphertext.encode("ascii"))
            .decode("utf-8")
        )
    except (InvalidToken, ValueError) as exc:
        raise ValueError("模型凭证无法解密") from exc


def mask_secret(value: str) -> str:
    if not value:
        return "****"
    return f"****{value[-4:]}" if len(value) > 4 else "****"


def hash_ip(ip: str, settings: Settings | None = None) -> str:
    """IP 只保存不可逆摘要，避免会话表保存原始网络地址。"""
    config = settings or get_settings()
    return hmac.new(
        config.secret_key.encode("utf-8"),
        ip.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def origin_is_allowed(origin: str | None, referer: str | None, settings: Settings) -> bool:
    """Refresh/Logout 只接受配置白名单中的同源请求。"""
    candidate = (origin or referer or "").strip().rstrip("/")
    if not candidate:
        return False
    return any(
        candidate == allowed or candidate.startswith(f"{allowed}/")
        for allowed in settings.allowed_origins
    )
