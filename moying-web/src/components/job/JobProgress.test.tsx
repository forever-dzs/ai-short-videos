import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { JobProgress } from "@/components/job/JobProgress";
import type { Job } from "@/interface/job";

const baseJob: Job = {
  id: "job-1",
  project_id: "project-1",
  job_type: "STORYBOARD_SPLIT",
  status: "CANCELLED",
  progress: 10,
  stage: "读取剧集版本",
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
  created_at: new Date(Date.now() - 60_000).toISOString(),
  started_at: new Date(Date.now() - 60_000).toISOString(),
  finished_at: new Date().toISOString(),
};

describe("JobProgress", () => {
  it("renders cancelled jobs with a static non-active progress style", () => {
    const { container } = render(<JobProgress job={baseJob} />);

    expect(container.querySelector(".ant-progress-status-active")).toBeNull();
    expect(container.querySelector(".ant-progress-status-normal")).not.toBeNull();
    expect(screen.getByText("已取消")).toBeInTheDocument();
    expect(screen.queryByText(/已运行/)).not.toBeInTheDocument();
  });

  it("keeps running jobs in the active state", () => {
    const { container } = render(
      <JobProgress job={{ ...baseJob, status: "RUNNING", finished_at: null }} />,
    );

    expect(container.querySelector(".ant-progress-status-active")).not.toBeNull();
  });
});
