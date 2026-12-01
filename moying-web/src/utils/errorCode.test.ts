import { ERROR_CODE_TEXT, getErrorMessage } from "@/utils/errorCode";

describe("errorCode", () => {
  it("maps known business errors to Chinese copy", () => {
    expect(
      getErrorMessage({
        code: "PROVIDER_TIMEOUT_UNKNOWN",
        message: "raw provider message",
        retryable: false,
      }),
    ).toBe(ERROR_CODE_TEXT.PROVIDER_TIMEOUT_UNKNOWN);
  });

  it("falls back to the server message for unknown codes", () => {
    expect(
      getErrorMessage({ code: "UNKNOWN", message: "服务暂不可用", retryable: true }),
    ).toBe("服务暂不可用");
  });

  it("maps content policy rejections to an actionable message", () => {
    expect(
      getErrorMessage({
        code: "PROVIDER_CONTENT_FILTERED",
        message: "raw provider message",
        retryable: false,
      }),
    ).toBe(ERROR_CODE_TEXT.PROVIDER_CONTENT_FILTERED);
  });

  it("maps replacement version conflicts to the restore-first instruction", () => {
    expect(
      getErrorMessage({
        code: "REPLACEMENT_VERSION_CONFLICT",
        message: "server message",
        retryable: false,
      }),
    ).toBe("请先恢复原剧集版本！");
  });
});
