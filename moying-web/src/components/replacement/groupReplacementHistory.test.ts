import { describe, expect, it } from "vitest";
import { groupReplacementHistory } from "@/components/replacement/groupReplacementHistory";
import type { ReplacementHistoryItem } from "@/interface/replacement";

const item = (
  overrides: Partial<ReplacementHistoryItem>,
): ReplacementHistoryItem => ({
  batch_id: "batch-1",
  kind: "RESET_EPISODES",
  root_name: "冬恋 · 旧分集下游",
  project_id: "project-1",
  script_id: "script-1",
  episode_id: null,
  parent_batch_id: null,
  created_at: "2026-11-29T08:00:00Z",
  purge_after: "2026-12-06T08:00:00Z",
  remaining_seconds: 1000,
  item_counts: {},
  source_job_id: null,
  dependent_count: 1,
  restorable: true,
  blocked_reason: null,
  ...overrides,
});

describe("groupReplacementHistory", () => {
  it("groups storyboard history under its split episode batch", () => {
    const groups = groupReplacementHistory([
      item({}),
      item({
        batch_id: "batch-2",
        kind: "RESET_STORYBOARD",
        root_name: "第 02 集 · 上门 · 旧分镜",
        episode_id: "episode-2",
        parent_batch_id: "batch-1",
        dependent_count: 0,
      }),
    ]);

    expect(groups).toHaveLength(1);
    expect(groups[0].parent.batch_id).toBe("batch-1");
    expect(groups[0].children.map((child) => child.batch_id)).toEqual([
      "batch-2",
    ]);
  });
});
