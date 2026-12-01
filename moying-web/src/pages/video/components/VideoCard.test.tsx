import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { VideoLibraryItem } from "@/interface/video";
import { VideoCard } from "@/pages/video/components/VideoCard";

const item = {
  resource_type: "SEGMENT",
  data: {
    id: "segment-1",
    name: "镜头 01 · 片段1",
    duration_sec: 15,
    aspect_ratio: "9:16",
    label_status: "APPLIED",
    status: "SUCCEEDED",
    media_object_id: "media-1",
  },
} as unknown as VideoLibraryItem;

describe("VideoCard", () => {
  it("shows duration and source without label status or download action", () => {
    const onPlay = vi.fn();
    render(
      <VideoCard
        item={item}
        title="镜头 01 · 片段1"
        thumbnailUrl="/assets/shot-1.jpg"
        aspectRatio="9:16"
        durationSec={15}
        selectionMode={false}
        selected={false}
        onToggle={vi.fn()}
        onPlay={onPlay}
      />,
    );
    expect(screen.getByText("15s")).toHaveClass("video-duration");
    expect(screen.getByText("按镜头生成")).toHaveClass("video-source");
    expect(screen.queryByText("已标识")).not.toBeInTheDocument();
    expect(screen.queryByText("下载")).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("镜头 01 · 片段1"));
    expect(onPlay).toHaveBeenCalled();
  });
});
