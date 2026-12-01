"""密码、JWT 与凭证加密单元测试。"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    hash_refresh_token,
    mask_secret,
    verify_password,
)


def test_password_hash_and_verify() -> None:
    digest = hash_password("StrongPassword123")
    assert digest != "StrongPassword123"
    assert verify_password("StrongPassword123", digest)
    assert not verify_password("wrong-password", digest)


def test_access_token_round_trip_and_expiry() -> None:
    settings = get_settings()
    assert settings.access_token_expire_minutes == 30
    assert settings.refresh_token_expire_days == 1
    user_id = uuid.uuid4()
    token = create_access_token(user_id, settings=settings)
    payload = decode_access_token(token, settings)
    assert payload["sub"] == str(user_id)
    assert payload["type"] == "access"

    expired = create_access_token(
        user_id,
        settings=settings,
        now=datetime.now(UTC) - timedelta(days=1),
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(expired, settings)


def test_secret_encryption_and_masking() -> None:
    settings = get_settings()
    ciphertext = encrypt_secret("sk-secret-value", settings)
    assert ciphertext != "sk-secret-value"
    assert decrypt_secret(ciphertext, settings) == "sk-secret-value"
    assert mask_secret("sk-secret-value") == "****alue"
    assert hash_refresh_token("token") == hash_refresh_token("token")
