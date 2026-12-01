import { render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { ShotDetail } from "@/interface/shot";
import { AssetGenDialog } from "@/pages/storyboard/components/AssetGenDialog";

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
        id: "relation-active",
        asset_id: "asset-active",
        asset_version_id: "asset-version-active",
        asset_type: "CHARACTER",
        asset_name: "已有图片资产",
        asset_prompt: null,
        asset_description: null,
        relation_type: "CHARACTER",
        relation_source: "REFERENCE",
        thumbnail_url: "/asset-active.jpg",
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
      {
        id: "relation-unreferenced",
        asset_id: "asset-unreferenced",
        asset_version_id: "asset-version-unreferenced",
        asset_type: "SCENE",
        asset_name: "未引用场景",
        asset_prompt: null,
        asset_description: null,
        relation_type: "SCENE",
        relation_source: "SHOT",
        thumbnail_url: "/asset-unreferenced.jpg",
        prompt_reference_enabled: false,
        reference_status: "ACTIVE",
      },
      {
        id: "relation-1",
        asset_id: "asset-pending",
        asset_version_id: "asset-version-pending",
        asset_type: "PROP",
        asset_name: "待生成行李箱",
        asset_prompt: "行李箱设定图",
        asset_description: null,
        relation_type: "PROP",
        relation_source: "SHOT",
        thumbnail_url: null,
        prompt_reference_enabled: true,
        reference_status: "NO_IMAGE",
      },
      {
        id: "relation-2",
        asset_id: "asset-deleted",
        asset_version_id: "asset-version-deleted",
        asset_type: "SCENE",
        asset_name: "已删除客厅",
        asset_prompt: null,
        asset_description: null,
        relation_type: "SCENE",
        relation_source: "REFERENCE",
        thumbnail_url: null,
        prompt_reference_enabled: true,
        reference_status: "ASSET_DELETED",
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

beforeAll(() => {
  const original = window.getComputedStyle.bind(window);
  vi.spyOn(window, "getComputedStyle").mockImplementation((element) =>
    original(element),
  );
});

describe("AssetGenDialog", () => {
  it("keeps assets without generated images available for generation", () => {
    render(
      <AssetGenDialog
        detail={detail}
        open
        loading={false}
        hasImageModel
        onClose={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByText("待生成行李箱")).toBeInTheDocument();
    expect(screen.queryByText("已删除客厅")).not.toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: "已有图片资产 引用资产" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("checkbox", { name: "选择 未引用场景" }),
    ).toBeEnabled();
    expect(
      screen.getByRole("checkbox", { name: "选择 待生成行李箱" }),
    ).toBeEnabled();
    expect(screen.getByText("引用资产")).toBeInTheDocument();
    expect(
      screen.getByText(
        "1 个资产待生成图片；1 个引用资产已置灰；1 个已删除资产已隐藏",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/费用|报价|成本/)).not.toBeInTheDocument();
  });
});
