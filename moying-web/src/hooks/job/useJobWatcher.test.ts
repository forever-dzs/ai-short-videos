import { describe, expect, it } from "vitest";
import type { Job } from "@/interface/job";
import {
  JOB_POLL_INTERVAL_MS,
  shouldPollJob,
} from "@/hooks/job/useJobWatcher";

const buildJob = (status: Job["status"]): Job =>
  ({
    status,
  }) as Job;

describe("shouldPollJob", () => {
  it("polls before a job snapshot is available", () => {
    expect(shouldPollJob(undefined)).toBe(true);
    expect(JOB_POLL_INTERVAL_MS).toBe(5_000);
  });

  it("polls while the job is active", () => {
    expect(shouldPollJob(buildJob("RUNNING"))).toBe(true);
    expect(shouldPollJob(buildJob("QUEUED"))).toBe(true);
    expect(shouldPollJob(buildJob("WAITING_PROVIDER"))).toBe(true);
  });

  it("stops polling after a terminal status", () => {
    expect(shouldPollJob(buildJob("SUCCEEDED"))).toBe(false);
    expect(shouldPollJob(buildJob("FAILED"))).toBe(false);
    expect(shouldPollJob(buildJob("CANCELLED"))).toBe(false);
  });

  it("stops polling when the job no longer exists", () => {
    expect(
      shouldPollJob(undefined, {
        code: "RESOURCE_NOT_FOUND",
        message: "任务不存在",
        status: 404,
      }),
    ).toBe(false);
  });
});
