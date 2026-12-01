import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { ShotDetail } from "@/interface/shot";
import { VideoGenerateDialog } from "@/pages/storyboard/components/VideoGenerateDialog";

const detail = {
  shot: {
    id: "shot-1",
    project_id: "project-1",
    episode_id: "episode-1",
    shot_no: 1,
    title: "对峙",
    status: "READY",
    current_version: 1,
    review_status: "APPROVED",
    scene_description: "客厅",
    current_version_id: "shot-version-1",
    dialogue: null,
    duration_sec: 14,
    camera_movement: null,
    image_prompt: null,
    video_prompt: "缓慢推进",
    shot_size: "中景",
    has_video: false,
    video_count: 0,
    created_at: "2026-11-28T00:00:00Z",
    updated_at: "2026-11-28T00:00:00Z",
    assets: [
      {
        id: "relation-1",
        asset_id: "asset-1",
        asset_version_id: "asset-version-1",
        asset_type: "CHARACTER",
        asset_name: "周珍",
        asset_prompt: null,
        asset_description: null,
        relation_type: "CHARACTER",
        relation_source: "SHOT",
        thumbnail_url: null,
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
      {
        id: "relation-2",
        asset_id: "asset-2",
        asset_version_id: "asset-version-2",
        asset_type: "CHARACTER",
        asset_name: "祝时雨",
        asset_prompt: null,
        asset_description: null,
        relation_type: "CHARACTER",
        relation_source: "SHOT",
        thumbnail_url: null,
        prompt_reference_enabled: false,
        reference_status: "ACTIVE",
      },
      {
        id: "relation-3",
        asset_id: "asset-3",
        asset_version_id: "asset-version-3",
        asset_type: "SCENE",
        asset_name: "已删除场景",
        asset_prompt: null,
        asset_description: null,
        relation_type: "SCENE",
        relation_source: "SHOT",
        thumbnail_url: null,
        prompt_reference_enabled: true,
        reference_status: "ASSET_DELETED",
      },
      {
        id: "relation-4",
        asset_id: "asset-4",
        asset_version_id: "asset-version-4",
        asset_type: "PROP",
        asset_name: "待生成道具",
        asset_prompt: null,
        asset_description: null,
        relation_type: "PROP",
        relation_source: "SHOT",
        thumbnail_url: null,
        prompt_reference_enabled: true,
        reference_status: "NO_IMAGE",
      },
    ],
  },
  version: {
    id: "shot-version-1",
    shot_id: "shot-1",
    version: 1,
    scene_description: "客厅",
    dialogue: null,
    camera_movement: null,
    image_prompt: null,
    video_prompt: "缓慢推进",
    video_prompt_override: null,
    duration_sec: 14,
    shot_size: "中景",
    review_status: "APPROVED",
    source_episode_version_id: null,
    content_hash: "hash",
    created_at: "2026-11-28T00:00:00Z",
  },
  video_prompt_preview: "缓慢推进",
  review_history: [],
} as unknown as ShotDetail;

beforeAll(() => {
  const original = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    original(element),
  );
});

describe("VideoGenerateDialog", () => {
  it("submits only the selected aspect ratio", () => {
    const onSubmit = vi.fn();
    render(
      <VideoGenerateDialog
        detail={detail}
        open
        loading={false}
        defaultAspectRatio="9:16"
        hasVideoModel
        modelName="MiniMax-H3-Lite"
        onClose={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    fireEvent.click(screen.getByText("16:9 横屏"));
    fireEvent.click(screen.getByRole("button", { name: "创建视频任务" }));
    expect(onSubmit).toHaveBeenCalledWith("16:9");
  });

  it("uses only prompt-reference-enabled assets for reference count", () => {
    render(
      <VideoGenerateDialog
        detail={detail}
        open
        loading={false}
        defaultAspectRatio="9:16"
        hasVideoModel
        modelName="MiniMax-H3-Lite"
        onClose={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );
    expect(screen.getByText("使用 1 张资产参考图")).toBeInTheDocument();
    expect(screen.queryByText("输入方式")).not.toBeInTheDocument();
    expect(screen.queryByText("首尾帧")).not.toBeInTheDocument();
  });
});
