import { describe, expect, it } from "vitest";
import type { Job } from "@/interface/job";
import { selectCreateFlowResume } from "@/pages/projectCreate/resume";

const job = (id: string, jobType: string, createdAt: string): Job =>
  ({
    id,
    project_id: "project-1",
    job_type: jobType,
    status: "RUNNING",
    progress: 20,
    stage: null,
    waiting_reason: null,
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: {},
    error_code: null,
    error_message: null,
    created_at: createdAt,
    started_at: createdAt,
    finished_at: null,
  }) as Job;

describe("project creation task resume", () => {
  it("resumes an active script generation job", () => {
    const result = selectCreateFlowResume([
      job("parse-1", "PARSE_NOVEL", "2026-11-29T10:00:00Z"),
      job("script-1", "GENERATE_SCRIPT", "2026-11-29T10:01:00Z"),
    ]);
    expect(result?.phase).toBe("generating");
    expect(result?.job.id).toBe("script-1");
  });

  it("resumes an active novel parse when no script job exists", () => {
    const result = selectCreateFlowResume([
      job("parse-1", "PARSE_NOVEL", "2026-11-29T10:00:00Z"),
      job("storyboard-1", "STORYBOARD_SPLIT", "2026-11-29T10:02:00Z"),
    ]);
    expect(result?.phase).toBe("parsing");
    expect(result?.job.id).toBe("parse-1");
  });

  it("ignores unrelated active jobs", () => {
    expect(
      selectCreateFlowResume([
        job("storyboard-1", "STORYBOARD_SPLIT", "2026-11-29T10:02:00Z"),
      ]),
    ).toBeNull();
  });
});
