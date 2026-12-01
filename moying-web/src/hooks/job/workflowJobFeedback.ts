import type { Job } from "@/interface/job";
import { ERROR_CODE_TEXT } from "@/utils/errorCode";

interface WorkflowJobFeedbackTexts {
  success: string;
  failure: string;
  cancelled: string;
}

export interface WorkflowJobFeedback {
  type: "success" | "error" | "info";
  content: string;
}

export const getWorkflowJobFeedback = (
  job: Job,
  texts: WorkflowJobFeedbackTexts,
): WorkflowJobFeedback => {
  if (job.status === "SUCCEEDED") {
    return { type: "success", content: texts.success };
  }
  if (job.status === "CANCELLED") {
    return { type: "info", content: texts.cancelled };
  }
  return {
    type: "error",
    content:
      ERROR_CODE_TEXT[job.error_code ?? ""] ??
      job.error_message ??
      texts.failure,
  };
};
