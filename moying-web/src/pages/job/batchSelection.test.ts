import { describe, expect, it } from "vitest";
import {
  isWholeSelectionEligible,
  selectionContainsRetriedJobs,
} from "@/pages/job/batchSelection";

interface TestJob {
  id: string;
  status: "FAILED" | "SUCCEEDED" | "RUNNING";
}

const failed = (id: string): TestJob => ({ id, status: "FAILED" });
const succeeded = (id: string): TestJob => ({ id, status: "SUCCEEDED" });
const running = (id: string): TestJob => ({ id, status: "RUNNING" });

describe("isWholeSelectionEligible", () => {
  it("rejects an empty selection", () => {
    expect(isWholeSelectionEligible([], [], () => true)).toBe(false);
  });

  it("allows a selection where every job is eligible", () => {
    const jobs = [failed("1"), failed("2")];
    expect(
      isWholeSelectionEligible(
        jobs.map((job) => job.id),
        jobs,
        (job) => job.status === "FAILED",
      ),
    ).toBe(true);
  });

  it("rejects mixed selections", () => {
    const jobs = [failed("1"), succeeded("2")];
    expect(
      isWholeSelectionEligible(
        jobs.map((job) => job.id),
        jobs,
        (job) => job.status === "FAILED",
      ),
    ).toBe(false);
  });

  it("rejects selections containing stale ids", () => {
    const jobs = [failed("1")];
    expect(
      isWholeSelectionEligible(["1", "stale"], jobs, (job) => job.status === "FAILED"),
    ).toBe(false);
  });

  it("supports a cancel eligibility predicate", () => {
    const jobs = [running("1"), running("2")];
    expect(
      isWholeSelectionEligible(
        jobs.map((job) => job.id),
        jobs,
        (job) => job.status === "RUNNING",
      ),
    ).toBe(true);
  });

  it("detects failed jobs that already have a retry child", () => {
    expect(
      selectionContainsRetriedJobs([
        { status: "FAILED", has_retry_child: true },
        { status: "FAILED", has_retry_child: false },
      ]),
    ).toBe(true);
    expect(
      selectionContainsRetriedJobs([
        { status: "SUCCEEDED", has_retry_child: true },
      ]),
    ).toBe(false);
  });
});
