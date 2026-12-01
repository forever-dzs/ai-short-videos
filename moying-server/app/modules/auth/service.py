"""Authentication rules, refresh-token rotation, and identity boundaries."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import UserStatus
from app.core.error_codes import ErrorCode
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_ip,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.db.models.user import AuthSession, User
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import LoginResult, UserOut, normalize_phone
from app.utils.datetime import ensure_utc, utc_now


@dataclass(frozen=True)
class IssuedSession:
    raw_refresh_token: str
    session: AuthSession


class AuthService:
    """Refresh tokens are stored as hashes and rotated on every refresh."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.repository = AuthRepository(session)

    async def register(self, phone: str, password: str) -> UserOut:
        normalized = normalize_phone(phone)
        if await self.repository.get_user_by_phone(normalized) is not None:
            raise ConflictError("该手机号已注册", ErrorCode.RESOURCE_STATE_CONFLICT)
        user = User(
            phone=normalized,
            password_hash=hash_password(password),
            status=UserStatus.ACTIVE.value,
        )
        try:
            await self.repository.add_user(user)
            await self.repository.commit()
        except IntegrityError as exc:
            await self.repository.rollback()
            if await self.repository.get_user_by_phone(normalized) is not None:
                raise ConflictError(
                    "该手机号已注册",
                    ErrorCode.RESOURCE_STATE_CONFLICT,
                ) from exc
            raise
        return UserOut.model_validate(user)

    async def login(
        self,
        phone: str,
        password: str,
        *,
        user_agent: str | None,
        ip_address: str | None,
    ) -> tuple[LoginResult, IssuedSession]:
        normalized = normalize_phone(phone)
        user = await self.repository.get_user_by_phone(normalized)
        if (
            user is None
            or user.status != UserStatus.ACTIVE.value
            or not verify_password(password, user.password_hash)
        ):
            raise AuthenticationError(
                "手机号或密码错误",
                ErrorCode.INVALID_CREDENTIALS,
            )
        issued = self._new_session(
            user,
            family_id=uuid.uuid4(),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        user.last_login_at = utc_now()
        await self.repository.add_session(issued.session)
        await self.repository.commit()
        return self._login_result(user), issued

    async def refresh(
        self,
        raw_refresh_token: str | None,
        *,
        user_agent: str | None,
        ip_address: str | None,
    ) -> tuple[LoginResult, IssuedSession]:
        if not raw_refresh_token:
            raise AuthenticationError("缺少 Refresh Token")
        token_hash = hash_refresh_token(raw_refresh_token)
        current = await self.repository.get_session_by_hash(token_hash)
        now = utc_now()
        if current is None:
            raise AuthenticationError("Refresh Token 无效")
        user = await self.repository.get_user_by_id(current.user_id)
        if user is None or user.status != UserStatus.ACTIVE.value:
            raise AuthenticationError("用户不可用")
        if ensure_utc(current.expires_at) <= now:
            raise AuthenticationError("登录状态已过期")
        if current.revoked_at is not None:
            if current.replaced_by_session_id is not None:
                await self.repository.revoke_family_active(current.token_family_id, now)
                await self.repository.commit()
            raise AuthenticationError("登录状态已失效")

        current.revoked_at = now
        current.last_used_at = now
        issued = self._new_session(
            user,
            family_id=current.token_family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.repository.add_session(issued.session)
        current.replaced_by_session_id = issued.session.id
        await self.repository.commit()
        return self._login_result(user), issued

    async def logout(self, raw_refresh_token: str | None) -> None:
        """Revoke the current refresh session; repeated logout stays idempotent."""
        if not raw_refresh_token:
            return
        current = await self.repository.get_session_by_hash(hash_refresh_token(raw_refresh_token))
        if current is None or current.revoked_at is not None:
            return
        current.revoked_at = utc_now()
        await self.repository.commit()

    def _new_session(
        self,
        user: User,
        *,
        family_id: uuid.UUID,
        user_agent: str | None,
        ip_address: str | None,
    ) -> IssuedSession:
        raw_token = generate_refresh_token()
        auth_session = AuthSession(
            user_id=user.id,
            refresh_token_hash=hash_refresh_token(raw_token),
            token_family_id=family_id,
            expires_at=utc_now() + timedelta(days=self.settings.refresh_token_expire_days),
            user_agent=(user_agent or "")[:512] or None,
            ip_hash=hash_ip(ip_address, self.settings) if ip_address else None,
        )
        return IssuedSession(raw_refresh_token=raw_token, session=auth_session)

    def _login_result(self, user: User) -> LoginResult:
        return LoginResult(
            access_token=create_access_token(user.id, settings=self.settings),
            expires_in=self.settings.access_token_expire_minutes * 60,
            session_expires_in=self.settings.refresh_token_expire_days * 24 * 60 * 60,
            user=UserOut.model_validate(user),
        )
