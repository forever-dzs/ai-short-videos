import type { ApiError } from "@/interface/error";

export const ERROR_CODE_TEXT: Record<string, string> = {
  VALIDATION_ERROR: "请检查填写内容",
  VERSION_CONFLICT: "内容已在其他位置更新",
  MODEL_CONFIG_INVALID: "模型配置不可用",
  MODEL_CONFIG_REQUIRED: "请先配置可用的模型",
  UNSUPPORTED_PROVIDER: "当前服务端不支持该 Provider",
  PROVIDER_AUTH_FAILED: "API Key 无效或权限不足",
  PROVIDER_BASE_URL_INVALID: "Base URL 不安全或格式无效",
  PROVIDER_MODEL_UNAVAILABLE: "模型名称不存在或不可用",
  PROVIDER_TEST_UNSUPPORTED: "该 Provider 暂不支持连通性测试",
  PROVIDER_RATE_LIMITED: "模型供应商请求过于频繁",
  PROVIDER_TIMEOUT_UNKNOWN: "模型任务结果待确认，请勿重复提交",
  PROVIDER_TASK_FAILED: "模型生成失败",
  PROVIDER_CONTENT_FILTERED: "模型安全策略拒绝了本次请求，请调整敏感内容后重试",
  VIDEO_DURATION_UNSUPPORTED: "当前模型不支持该镜头时长",
  JOB_NOT_RETRYABLE: "当前任务不可重试",
  JOB_ALREADY_RETRIED: "该任务已创建后续重试任务，请从最新失败任务继续重试",
  JOB_ACTIVE: "下游任务正在进行中，请等待完成再进行此操作",
  ASSET_IN_USE: "资产仍被镜头引用",
  MEDIA_UPLOAD_INCOMPLETE: "文件上传不完整",
  AIGC_LABEL_FAILED: "内容标识失败，暂不可下载",
  PERMISSION_DENIED: "无权访问该资源",
  RESOURCE_NOT_FOUND: "资源不存在",
  RESOURCE_DELETED: "资源已删除",
  RESTORE_CONFLICT: "恢复冲突",
  REPLACEMENT_VERSION_CONFLICT: "请先恢复原剧集版本！",
  INVALID_REFRESH_TOKEN: "登录状态已过期",
  INTERNAL_ERROR: "服务异常，请稍后重试",
  QUOTA_EXCEEDED: "供应商额度或已配置限制已触发",
};

export const getErrorMessage = (error: unknown): string => {
  if (typeof error === "object" && error !== null) {
    const candidate = error as Partial<ApiError>;
    if (candidate.code && ERROR_CODE_TEXT[candidate.code]) {
      return ERROR_CODE_TEXT[candidate.code];
    }
    if (candidate.message) return candidate.message;
  }
  if (error instanceof Error) return error.message;
  return "操作失败，请稍后重试";
};

export const isApiError = (error: unknown): error is ApiError =>
  typeof error === "object" &&
  error !== null &&
  "code" in error &&
  typeof (error as ApiError).code === "string";

export const isAbortError = (error: unknown): boolean =>
  error instanceof DOMException
    ? ["AbortError", "CanceledError"].includes(error.name)
    : typeof error === "object" &&
      error !== null &&
      (("name" in error &&
        ["AbortError", "CanceledError"].includes(
          String((error as { name?: unknown }).name),
        )) ||
        ("code" in error &&
          ["ABORTED", "ERR_CANCELED"].includes(
            String((error as { code?: unknown }).code),
          )));
