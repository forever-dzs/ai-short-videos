"""Auth HTTP 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, settings_dependency
from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.core.response import ApiResponse, success_response
from app.core.security import origin_is_allowed
from app.db.models.user import User
from app.db.session import get_db
from app.modules.auth.schemas import (
    LoginRequest,
    LoginResult,
    LogoutResult,
    RegisterRequest,
    UserOut,
)
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["Auth"])


def _verify_origin(request: Request, settings: Settings) -> None:
    if not origin_is_allowed(
        request.headers.get("origin"),
        request.headers.get("referer"),
        settings,
    ):
        raise AppError(403, ErrorCode.ORIGIN_NOT_ALLOWED, "请求来源不被允许")


def _set_refresh_cookie(
    response: Response,
    raw_token: str,
    settings: Settings,
) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="lax",
        path=f"{settings.api_prefix}/auth",
    )


@router.post("/register", response_model=ApiResponse[UserOut])
async def register(
    payload: RegisterRequest,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[UserOut]:
    service = AuthService(session, settings)
    return success_response(await service.register(payload.phone, payload.password))


@router.post("/login", response_model=ApiResponse[LoginResult])
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[LoginResult]:
    service = AuthService(session, settings)
    result, issued = await service.login(
        payload.phone,
        payload.password,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_refresh_cookie(response, issued.raw_refresh_token, settings)
    return success_response(result)


@router.post("/refresh", response_model=ApiResponse[LoginResult])
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[LoginResult]:
    _verify_origin(request, settings)
    service = AuthService(session, settings)
    result, issued = await service.refresh(
        request.cookies.get(settings.refresh_cookie_name),
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    _set_refresh_cookie(response, issued.raw_refresh_token, settings)
    return success_response(result)


@router.post("/logout", response_model=ApiResponse[LogoutResult])
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(settings_dependency),
) -> ApiResponse[LogoutResult]:
    _verify_origin(request, settings)
    await AuthService(session, settings).logout(request.cookies.get(settings.refresh_cookie_name))
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=f"{settings.api_prefix}/auth",
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return success_response(LogoutResult())


@router.get("/me", response_model=ApiResponse[UserOut])
async def me(current_user: User = Depends(get_current_user)) -> ApiResponse[UserOut]:
    return success_response(UserOut.model_validate(current_user))
