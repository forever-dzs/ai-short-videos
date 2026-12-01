import { describe, expect, it } from "vitest";
import {
  activeVideoJobIdsByShot,
  shouldConfirmVideoSplit,
  videoSplitLimitText,
} from "@/pages/storyboard/videoGeneration";
import type { Job } from "@/interface/job";

const model = {
  supported_video_durations: [5],
  max_video_duration_sec: 5,
};

describe("video generation duration confirmation", () => {
  it("requires confirmation when the exact shot duration is unsupported", () => {
    expect(shouldConfirmVideoSplit(model, 14)).toBe(true);
  });

  it("does not require confirmation for a supported exact duration", () => {
    expect(shouldConfirmVideoSplit(model, 5)).toBe(false);
  });

  it("requires confirmation when only a maximum duration is configured", () => {
    const maximumOnly = {
      supported_video_durations: null,
      max_video_duration_sec: 10,
    };
    expect(shouldConfirmVideoSplit(maximumOnly, 14)).toBe(true);
    expect(shouldConfirmVideoSplit(maximumOnly, 8)).toBe(false);
  });

  it("builds the duration limit prompt text", () => {
    expect(videoSplitLimitText(model)).toBe(
      "当前模型最多支持单镜头时长 5 秒",
    );
  });
});

describe("activeVideoJobIdsByShot", () => {
  it("restores active single-shot video progress from the job summary", () => {
    const jobs = [
      {
        id: "job-1",
        job_type: "VIDEO_GENERATION_BATCH",
        status: "WAITING_PROVIDER",
        input_summary: {
          episode_id: "episode-1",
          shot_ids: ["shot-1"],
        },
      } as unknown as Job,
    ];

    expect(activeVideoJobIdsByShot(jobs, "episode-1", ["WAITING_PROVIDER"])).toEqual({
      "shot-1": "job-1",
    });
  });
});

