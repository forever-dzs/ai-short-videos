"""Job 手动重试的错误分类。"""

from __future__ import annotations

import pytest

from app.core.error_codes import ErrorCode
from app.core.exceptions import AppError
from app.modules.jobs.retry_policy import ensure_retryable


def test_ai_output_invalid_allows_manual_retry() -> None:
    ensure_retryable(ErrorCode.AI_OUTPUT_INVALID)


def test_validation_error_still_rejects_manual_retry() -> None:
    with pytest.raises(AppError) as error:
        ensure_retryable(ErrorCode.VALIDATION_ERROR)

    assert error.value.error_code == ErrorCode.JOB_NOT_RETRYABLE


def test_content_filter_allows_manual_retry() -> None:
    ensure_retryable(ErrorCode.PROVIDER_CONTENT_FILTERED)
