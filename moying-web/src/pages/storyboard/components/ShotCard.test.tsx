import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ShotDetail } from "@/interface/shot";
import { ShotCard } from "@/pages/storyboard/components/ShotCard";

const detail = {
  shot: {
    id: "shot-1",
    project_id: "project-1",
    episode_id: "episode-1",
    shot_no: 1,
    title: "客厅对峙",
    status: "READY",
    current_version: 1,
    review_status: "APPROVED",
    scene_description: "客厅里的对峙",
    current_version_id: "shot-version-1",
    dialogue: null,
    duration_sec: 10,
    camera_movement: null,
    image_prompt: null,
    video_prompt: "缓慢推进",
    shot_size: "中景",
    has_video: false,
    video_count: 0,
    created_at: "2026-11-29T00:00:00Z",
    updated_at: "2026-11-29T00:00:00Z",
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
        thumbnail_url: "/asset-1.jpg",
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
      {
        id: "relation-2",
        asset_id: "asset-2",
        asset_version_id: "asset-version-2",
        asset_type: "SCENE",
        asset_name: "旧客厅",
        asset_prompt: null,
        asset_description: null,
        relation_type: "SCENE",
        relation_source: "SHOT",
        thumbnail_url: "/asset-2.jpg",
        prompt_reference_enabled: true,
        reference_status: "ASSET_DELETED",
      },
      {
        id: "relation-3",
        asset_id: "asset-3",
        asset_version_id: "asset-version-3",
        asset_type: "PROP",
        asset_name: "行李箱",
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
    scene_description: "客厅里的对峙",
    dialogue: null,
    camera_movement: null,
    image_prompt: null,
    video_prompt: "缓慢推进",
    video_prompt_override: null,
    duration_sec: 10,
    shot_size: "中景",
    review_status: "APPROVED",
    source_episode_version_id: null,
    content_hash: "hash",
    created_at: "2026-11-29T00:00:00Z",
  },
  video_prompt_preview: "缓慢推进",
  review_history: [],
} as unknown as ShotDetail;

describe("ShotCard", () => {
  it("marks deleted asset references as unavailable", () => {
    render(
      <ShotCard
        detail={detail}
        onOpenAssets={vi.fn()}
        onEditPrompt={vi.fn()}
        onGenerateAssetImage={vi.fn()}
        onGenerateVideo={vi.fn()}
        onViewVideo={vi.fn()}
        onReferenceAssets={vi.fn()}
      />,
    );

    expect(screen.getByText("旧客厅 · 已删除")).toHaveClass(
      "shot-asset-unavailable",
    );
    expect(screen.getByText("行李箱 · 待生成图片")).toHaveClass(
      "shot-asset-pending-image",
    );
    expect(
      screen.getByText("1 个可用资产引用 · 1 个待生成图片 · 1 个失效"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "查看资产" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "查看视频" })).toBeDisabled();
  });

  it("disables asset and video viewers when there is no actual media", () => {
    const noMediaDetail = {
      ...detail,
      shot: {
        ...detail.shot,
        has_video: false,
        video_count: 0,
        assets: detail.shot.assets.map((asset) => ({
          ...asset,
          thumbnail_url: null,
          reference_status: "NO_IMAGE" as const,
        })),
      },
    } as ShotDetail;

    render(
      <ShotCard
        detail={noMediaDetail}
        onOpenAssets={vi.fn()}
        onEditPrompt={vi.fn()}
        onGenerateAssetImage={vi.fn()}
        onGenerateVideo={vi.fn()}
        onViewVideo={vi.fn()}
        onReferenceAssets={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "查看资产" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "查看视频" })).toBeDisabled();
  });
});
