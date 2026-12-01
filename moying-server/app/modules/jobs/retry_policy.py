"""Job 失败重试分类。"""

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError

RETRYABLE_ERROR_CODES = {
    ErrorCode.PROVIDER_RATE_LIMITED,
    ErrorCode.PROVIDER_TIMEOUT_UNKNOWN,
    ErrorCode.PROVIDER_TASK_FAILED,
    ErrorCode.AIGC_LABEL_FAILED,
    ErrorCode.STORAGE_ERROR,
    ErrorCode.INTERNAL_ERROR,
    ErrorCode.WORKER_LEASE_EXPIRED,
    ErrorCode.AI_OUTPUT_INVALID,
    ErrorCode.PROVIDER_CONTENT_FILTERED,
}


def is_retryable_error(error_code: str | None) -> bool:
    return error_code in RETRYABLE_ERROR_CODES


def ensure_retryable(error_code: str | None) -> None:
    if not is_retryable_error(error_code):
        raise AppError(
            409,
            ErrorCode.JOB_NOT_RETRYABLE,
            "该失败类型不允许自动重试",
        )
