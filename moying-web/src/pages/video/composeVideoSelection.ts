import type { VideoLibraryItem } from "@/interface/video";

export type ComposableSegmentItem = Extract<
  VideoLibraryItem,
  { resource_type: "SEGMENT" }
>;

export const isComposableSegment = (
  item: VideoLibraryItem,
): item is ComposableSegmentItem =>
  item.resource_type === "SEGMENT" &&
  item.data.status === "SUCCEEDED" &&
  item.data.label_status === "APPLIED" &&
  Boolean(item.data.media_object_id);

export const composeCandidateSegments = (
  items: VideoLibraryItem[],
): ComposableSegmentItem[] =>
  items.filter(isComposableSegment).sort(
    (left, right) => left.data.segment_no - right.data.segment_no,
  );

export const segmentBatchId = (
  segments: ComposableSegmentItem[],
): string | null => segments[0]?.data.generation_batch_id ?? null;

export const canToggleComposeSegment = (
  segment: ComposableSegmentItem | null,
  selectedSegments: ComposableSegmentItem[],
): boolean => {
  if (!segment) return false;
  const activeBatchId = segmentBatchId(selectedSegments);
  return !activeBatchId || activeBatchId === segment.data.generation_batch_id;
};
