import { describe, expect, it } from "vitest";
import type { VideoLibraryItem, VideoSegment } from "@/interface/video";
import {
  canToggleComposeSegment,
  composeCandidateSegments,
} from "@/pages/video/composeVideoSelection";

const segment = (
  id: string,
  segmentNo: number,
  batchId: string,
  overrides: Record<string, unknown> = {},
): VideoLibraryItem => ({
  resource_type: "SEGMENT",
  data: {
    id,
    generation_batch_id: batchId,
    segment_no: segmentNo,
    status: "SUCCEEDED",
    label_status: "APPLIED",
    media_object_id: "media-1",
    ...overrides,
  } as VideoSegment,
});

describe("compose video selection", () => {
  it("keeps only successful, labeled segments with media and sorts by segment number", () => {
    const items = [
      segment("later", 2, "batch-a"),
      segment("failed", 1, "batch-a", { status: "FAILED" }),
      segment("unlabeled", 3, "batch-a", { label_status: "PENDING" }),
      segment("earlier", 1, "batch-a"),
    ];

    expect(composeCandidateSegments(items).map((item) => item.data.id)).toEqual([
      "earlier",
      "later",
    ]);
  });

  it("prevents mixing segments from different generation batches", () => {
    const [selected] = composeCandidateSegments([segment("a", 1, "batch-a")]);
    const [sameBatch] = composeCandidateSegments([segment("b", 2, "batch-a")]);
    const [otherBatch] = composeCandidateSegments([segment("c", 1, "batch-b")]);

    expect(canToggleComposeSegment(selected, [selected])).toBe(true);
    expect(canToggleComposeSegment(sameBatch, [selected])).toBe(true);
    expect(canToggleComposeSegment(otherBatch, [selected])).toBe(false);
  });
});
