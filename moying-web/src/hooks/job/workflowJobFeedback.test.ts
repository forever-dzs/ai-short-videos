import { describe, expect, it } from "vitest";
import type { Job } from "@/interface/job";
import { getWorkflowJobFeedback } from "@/hooks/job/workflowJobFeedback";

const texts = {
  success: "完成",
  failure: "失败",
  cancelled: "已取消",
};

const terminalJob = (
  status: Job["status"],
  errorCode: string | null = null,
): Job =>
  ({
    status,
    error_code: errorCode,
    error_message: status === "FAILED" ? "provider failed" : null,
  }) as Job;

describe("getWorkflowJobFeedback", () => {
  it("uses success feedback for succeeded jobs", () => {
    expect(getWorkflowJobFeedback(terminalJob("SUCCEEDED"), texts)).toEqual({
      type: "success",
      content: "完成",
    });
  });

  it("uses neutral feedback for cancelled jobs", () => {
    expect(getWorkflowJobFeedback(terminalJob("CANCELLED"), texts)).toEqual({
      type: "info",
      content: "已取消",
    });
  });

  it("uses the provider error message for failed jobs", () => {
    expect(getWorkflowJobFeedback(terminalJob("FAILED"), texts)).toEqual({
      type: "error",
      content: "provider failed",
    });
  });
});
