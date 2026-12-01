"""Auth API schemas for phone and password accounts."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")


def normalize_phone(value: str) -> str:
    normalized = re.sub(r"[\s-]", "", value)
    if normalized.startswith("+86"):
        normalized = normalized[3:]
    elif normalized.startswith("0086"):
        normalized = normalized[4:]
    if not PHONE_PATTERN.fullmatch(normalized):
        raise ValueError("手机号格式无效")
    return normalized


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    phone: str = Field(min_length=11, max_length=20)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return normalize_phone(value)


class LoginRequest(RegisterRequest):
    pass


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    phone: str
    status: str
    created_at: datetime


class LoginResult(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    session_expires_in: int
    user: UserOut


class LogoutResult(BaseModel):
    success: bool = True
