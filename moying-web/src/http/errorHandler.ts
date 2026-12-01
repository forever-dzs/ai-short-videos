import axios from "axios";
import type { ApiErrorResponse } from "@/interface/common";
import type { ApiError } from "@/interface/error";
import { getErrorMessage, isAbortError } from "@/utils/errorCode";
import { showErrorModal } from "@/utils/feedback";

const recentErrors = new Map<string, number>();

const shouldSkipModal = (error: ApiError): boolean =>
  isAbortError(error) ||
  error.code === "ABORTED" ||
  error.code === "VERSION_CONFLICT" ||
  error.code === "VALIDATION_ERROR" ||
  error.code === "ASSET_IN_USE" ||
  error.code === "JOB_ACTIVE" ||
  error.code === "EVENT_CURSOR_EXPIRED" ||
  error.code === "RESOURCE_NOT_FOUND" ||
  error.code === "REPLACEMENT_VERSION_CONFLICT" ||
  error.code === "INVALID_REFRESH_TOKEN" ||
  error.status === 401 ||
  error.status === 404;

const showOnce = (error: ApiError): void => {
  if (shouldSkipModal(error)) return;
  const key = `${error.code}:${error.message}`;
  const now = Date.now();
  const previous = recentErrors.get(key) ?? 0;
  if (now - previous < 3000) return;
  recentErrors.set(key, now);
  const detail = error.trace_id ? `\nTrace ID: ${error.trace_id}` : "";
  const retryAfter = error.retry_after
    ? `\n服务端建议 ${error.retry_after} 秒后重试`
    : "";
  showErrorModal({
    title: "请求失败",
    content: `${getErrorMessage(error)}${detail}${retryAfter}`,
    okText: "知道了",
  });
};

export const normalizeApiError = (error: unknown): ApiError => {
  if (axios.isAxiosError(error)) {
    if (isAbortError(error)) {
      return { code: "ABORTED", message: "请求已取消", retryable: true };
    }
    const payload = error.response?.data as Partial<ApiErrorResponse> | undefined;
    const errorData = payload?.data;
    const normalized: ApiError = {
      code:
        errorData?.error_code ??
        (payload?.code !== undefined ? String(payload.code) : "INTERNAL_ERROR"),
      message: getErrorMessage(payload ?? error),
      retryable:
        errorData?.retryable ?? (error.response?.status ?? 500) >= 500,
      details: errorData?.details,
      trace_id: errorData?.trace_id,
      status: error.response?.status,
      retry_after:
        error.response?.status === 429
          ? Number(error.response.headers["retry-after"]) || undefined
          : undefined,
    };
    showOnce(normalized);
    return normalized;
  }
  const fallback: ApiError = {
    code: "INTERNAL_ERROR",
    message: getErrorMessage(error),
    retryable: true,
  };
  showOnce(fallback);
  return fallback;
};
