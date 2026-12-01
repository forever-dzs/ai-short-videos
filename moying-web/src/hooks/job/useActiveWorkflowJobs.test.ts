import { describe, expect, it } from "vitest";
import type { Job } from "@/interface/job";
import { selectActiveWorkflowJobs } from "@/hooks/job/useActiveWorkflowJobs";

const job = (id: string, jobType: string, createdAt: string): Job =>
  ({
    id,
    job_type: jobType,
    created_at: createdAt,
  }) as Job;

describe("selectActiveWorkflowJobs", () => {
  it("keeps only the requested job types and sorts newest first", () => {
    const jobs = [
      job("old-video", "VIDEO_GENERATION_BATCH", "2026-01-01T00:00:00Z"),
      job("image", "IMAGE_GENERATION", "2026-01-03T00:00:00Z"),
      job("new-video", "VIDEO_GENERATION_BATCH", "2026-01-02T00:00:00Z"),
    ];

    expect(
      selectActiveWorkflowJobs(jobs, ["VIDEO_GENERATION_BATCH"]).map(
        (item) => item.id,
      ),
    ).toEqual(["new-video", "old-video"]);
  });

  it("returns all active jobs when no job type filter is provided", () => {
    const jobs = [
      job("split", "STORYBOARD_SPLIT", "2026-01-01T00:00:00Z"),
      job("image", "IMAGE_GENERATION", "2026-01-02T00:00:00Z"),
    ];

    expect(selectActiveWorkflowJobs(jobs).map((item) => item.id)).toEqual([
      "image",
      "split",
    ]);
  });
});
