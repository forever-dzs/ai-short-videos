import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { Episode } from "@/interface/episode";
import type { VideoLibraryItem, VideoSegment } from "@/interface/video";
import { ComposeVideoDialog } from "@/pages/video/components/ComposeVideoDialog";

const episode = {
  id: "episode-1",
  episode_no: 1,
  title: "相亲",
} as Episode;

const segment = (
  id: string,
  segmentNo: number,
  batchId: string,
): VideoLibraryItem => ({
  resource_type: "SEGMENT",
  data: {
    id,
    generation_batch_id: batchId,
    segment_no: segmentNo,
    status: "SUCCEEDED",
    label_status: "APPLIED",
    media_object_id: `media-${id}`,
    duration_sec: 5,
  } as VideoSegment,
});

beforeAll(() => {
  const original = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    original(element),
  );
});

describe("ComposeVideoDialog", () => {
  it("submits only checked segments and prevents mixing batches", () => {
    const onConfirm = vi.fn();
    render(
      <ComposeVideoDialog
        episode={episode}
        items={[
          segment("segment-2", 2, "batch-a"),
          segment("segment-b", 3, "batch-b"),
          segment("segment-1", 1, "batch-a"),
        ]}
        open
        loading={false}
        thumbnailFor={() => "/assets/shot-1.jpg"}
        onClose={vi.fn()}
        onConfirm={onConfirm}
      />,
    );

    const checkboxes = screen.getAllByRole("checkbox");
    fireEvent.click(checkboxes[0]);
    expect(checkboxes[1]).toBeEnabled();
    expect(checkboxes[2]).toBeDisabled();

    fireEvent.click(checkboxes[1]);
    fireEvent.click(screen.getByRole("button", { name: /确\s*定/ }));
    expect(onConfirm).toHaveBeenCalledWith("batch-a", [
      "segment-1",
      "segment-2",
    ]);
  });
});
