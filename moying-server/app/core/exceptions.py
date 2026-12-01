"""业务异常与统一 HTTP 错误映射。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.error_codes import ErrorCode


class AppError(Exception):
    """可安全返回给客户端的业务异常。"""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        self.details = details or {}
        self.retryable = retryable


class ValidationFailure(AppError):
    def __init__(self, message: str = "请求参数校验失败", details: dict[str, Any] | None = None):
        super().__init__(422, ErrorCode.VALIDATION_ERROR, message, details=details)


class AuthenticationError(AppError):
    def __init__(
        self,
        message: str = "登录状态无效",
        error_code: str = ErrorCode.INVALID_REFRESH_TOKEN,
    ) -> None:
        super().__init__(401, error_code, message)


class PermissionDenied(AppError):
    def __init__(self, message: str = "无权访问该资源") -> None:
        super().__init__(403, ErrorCode.PERMISSION_DENIED, message)


class ResourceNotFound(AppError):
    def __init__(self, message: str = "资源不存在") -> None:
        super().__init__(404, ErrorCode.RESOURCE_NOT_FOUND, message)


class ConflictError(AppError):
    def __init__(
        self,
        message: str,
        error_code: str = ErrorCode.RESOURCE_STATE_CONFLICT,
        *,
        details: dict[str, Any] | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(
            409,
            error_code,
            message,
            details=details,
            retryable=retryable,
        )


class InvalidStateTransition(AppError):
    def __init__(self, message: str = "当前状态不允许该操作") -> None:
        super().__init__(400, ErrorCode.INVALID_STATE_TRANSITION, message)


def translate_http_exception(exc: HTTPException) -> AppError:
    """将框架 HTTPException 转为统一业务异常。"""
    code_map = {
        400: ErrorCode.VALIDATION_ERROR,
        401: ErrorCode.INVALID_REFRESH_TOKEN,
        403: ErrorCode.PERMISSION_DENIED,
        404: ErrorCode.RESOURCE_NOT_FOUND,
        409: ErrorCode.RESOURCE_STATE_CONFLICT,
    }
    message = exc.detail if isinstance(exc.detail, str) else "请求处理失败"
    return AppError(
        exc.status_code,
        code_map.get(exc.status_code, ErrorCode.INTERNAL_ERROR),
        message,
    )
