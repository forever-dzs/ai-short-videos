import axios from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { showErrorModal } from "@/utils/feedback";

vi.mock("@/utils/feedback", () => ({
  showErrorModal: vi.fn(),
}));

import { normalizeApiError } from "@/http/errorHandler";

describe("normalizeApiError", () => {
  beforeEach(() => {
    vi.mocked(showErrorModal).mockReset();
  });

  it("treats axios request cancellation as an abort without a global error modal", () => {
    const normalized = normalizeApiError(new axios.CanceledError("canceled"));

    expect(normalized.code).toBe("ABORTED");
    expect(normalized.message).toBe("请求已取消");
    expect(showErrorModal).not.toHaveBeenCalled();
  });

  it("keeps background resource-not-found responses out of the global modal", () => {
    const error = new axios.AxiosError("Request failed");
    error.response = {
      status: 404,
      statusText: "Not Found",
      data: {
        code: 404,
        message: "资源不存在",
        data: {
          error_code: "RESOURCE_NOT_FOUND",
          retryable: false,
          details: {},
          trace_id: "trace-1",
        },
      },
      headers: {},
      config: { headers: {} } as never,
    };

    const normalized = normalizeApiError(error);

    expect(normalized.code).toBe("RESOURCE_NOT_FOUND");
    expect(showErrorModal).not.toHaveBeenCalled();
  });

  it("leaves replacement dependency conflicts to the history drawer", () => {
    const error = new axios.AxiosError("Request failed");
    error.response = {
      status: 409,
      statusText: "Conflict",
      data: {
        code: 409,
        message: "请先恢复原剧集版本！",
        data: {
          error_code: "REPLACEMENT_VERSION_CONFLICT",
          retryable: false,
          details: {},
          trace_id: "trace-2",
        },
      },
      headers: {},
      config: { headers: {} } as never,
    };

    const normalized = normalizeApiError(error);

    expect(normalized.code).toBe("REPLACEMENT_VERSION_CONFLICT");
    expect(showErrorModal).not.toHaveBeenCalled();
  });
});
