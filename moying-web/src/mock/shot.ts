import { http } from "msw";
import type {
  BindShotAssetsPayload,
  ShotAssetRef,
  ShotDetail,
  UpdateShotPromptPayload,
} from "@/interface/shot";
import { db } from "@/mock/data/db";
import {
  delay,
  fail,
  jsonBody,
  newId,
  ok,
  paginate,
  readNumber,
} from "@/mock/utils";

const previewFor = (
  version: ShotDetail["version"],
  assets: ShotDetail["shot"]["assets"],
): string => {
  if (version.video_prompt_override) return version.video_prompt_override;
  const references = assets.filter(
    (asset) => asset.thumbnail_url && asset.prompt_reference_enabled,
  );
  const sections: string[] = [];
  if (version.video_prompt) {
    sections.push(`### 镜头提示\n\n${version.video_prompt}`);
  }
  if (version.scene_description) {
    sections.push(`### 镜头内容\n\n${version.scene_description}`);
  }
  const camera = [version.shot_size, version.camera_movement].filter(Boolean).join("，");
  if (camera) {
    sections.push(`### 镜头语言\n\n${camera}`);
  }
  if (version.dialogue) {
    sections.push(`### 表演与台词\n\n${version.dialogue}`);
  }
  if (references.length > 0) {
    const mappings = references.map((asset, index) => {
      const assetType =
        asset.asset_type === "CHARACTER"
          ? "角色"
          : asset.asset_type === "SCENE"
            ? "场景"
            : "道具";
      return `- 参考图 ${index + 1}：${assetType}「${asset.asset_name}」`;
    });
    sections.push(`### 参考图\n\n${mappings.join("\n")}`);
    const definitions = references
      .filter((asset) => asset.asset_description)
      .map((asset) => {
        const assetType =
          asset.asset_type === "CHARACTER"
            ? "角色"
            : asset.asset_type === "SCENE"
              ? "场景"
              : "道具";
        return `- ${assetType}「${asset.asset_name}」：${asset.asset_description}`;
      });
    if (definitions.length > 0) {
      sections.push(`### 资产设定\n\n${definitions.join("\n")}`);
    }
  }
  return sections.join("\n\n");
};

const detailFor = (shotId: string): ShotDetail | null => {
  const shot = db.shots.find((item) => item.id === shotId);
  const version = db.shot_versions
    .filter((item) => item.shot_id === shotId)
    .sort((a, b) => b.version - a.version)[0];
  return shot && version
    ? {
        shot,
        version,
        video_prompt_preview: previewFor(version, shot.assets),
        review_history: db.shot_versions
          .filter((item) => item.shot_id === shotId)
          .sort((a, b) => b.version - a.version),
      }
    : null;
};

export const shotHandlers = [
  http.get("/api/v1/episodes/:episodeId/shots", async ({ params, request }) => {
    await delay(280);
    const url = new URL(request.url);
    const items = db.shots.filter((item) => item.episode_id === params.episodeId);
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 50),
      ),
    );
  }),
  http.get("/api/v1/shots/:id", async ({ params }) => {
    await delay(180);
    const detail = detailFor(String(params.id));
    return detail ? ok(detail) : fail("RESOURCE_NOT_FOUND", "Shot not found", 404);
  }),
  http.put("/api/v1/shots/:id/prompt", async ({ params, request }) => {
    await delay(340);
    const detail = detailFor(String(params.id));
    if (!detail) return fail("RESOURCE_NOT_FOUND", "Shot not found", 404);
    const payload = await jsonBody<UpdateShotPromptPayload>(request);
    if (payload.base_version !== detail.version.version) {
      return fail(
        "VERSION_CONFLICT",
        "Shot was updated elsewhere",
        409,
        { details: { current_version: detail.version.version } },
      );
    }
    const nextVersion = detail.version.version + 1;
    const videoPromptOverride = payload.use_default ? null : payload.video_prompt;
    if (payload.reference_asset_version_ids) {
      const selected = new Set(payload.reference_asset_version_ids);
      detail.shot.assets = detail.shot.assets.map((asset) =>
        asset.thumbnail_url
          ? {
              ...asset,
              prompt_reference_enabled: selected.has(asset.asset_version_id),
            }
          : asset,
      );
    }
    const version: import("@/interface/shot").ShotVersion = {
      ...detail.version,
      id: newId("shot-version"),
      version: nextVersion,
      video_prompt_override: videoPromptOverride,
      review_status: "PENDING",
      content_hash: `mock-shot-hash-${detail.shot.id}-${nextVersion}`,
      created_at: new Date().toISOString(),
    };
    db.shot_versions.push(version);
    detail.shot.current_version = version.version;
    detail.shot.current_version_id = version.id;
    detail.shot.updated_at = version.created_at;
    const result = {
      shot: detail.shot,
      version,
      video_prompt_preview: previewFor(version, detail.shot.assets),
      review_history: [version, ...detail.review_history],
    };
    return ok(result);
  }),
  http.post("/api/v1/shots/:id/assets", async ({ params, request }) => {
    await delay(340);
    const detail = detailFor(String(params.id));
    if (!detail) return fail("RESOURCE_NOT_FOUND", "Shot not found", 404);
    const payload = await jsonBody<BindShotAssetsPayload>(request);
    if (payload.base_version !== detail.version.version) {
      return fail("VERSION_CONFLICT", "Shot was updated elsewhere", 409, {
        details: { current_version: detail.version.version },
      });
    }
    const boundIds = new Set(detail.shot.assets.map((asset) => asset.asset_id));
    if (payload.asset_ids.some((assetId) => boundIds.has(assetId))) {
      return fail("VERSION_CONFLICT", "Asset already bound", 409);
    }
    const selected = payload.asset_ids
      .map((assetId) => db.assets.find((asset) => asset.id === assetId))
      .filter((asset): asset is NonNullable<typeof asset> => Boolean(asset));
    if (selected.length !== payload.asset_ids.length) {
      return fail("VALIDATION_ERROR", "Asset not found", 422);
    }
    const nextVersion = detail.version.version + 1;
    const version = {
      ...detail.version,
      id: newId("shot-version"),
      version: nextVersion,
      created_at: new Date().toISOString(),
    };
    db.shot_versions.push(version);
    detail.shot.assets = [
      ...detail.shot.assets,
      ...selected.map<ShotAssetRef>((asset) => ({
        id: newId("relation"),
        asset_id: asset.id,
        asset_version_id: asset.current_version_id ?? newId("asset-version"),
        asset_type: asset.asset_type,
        asset_name: asset.name,
        asset_prompt: null,
        asset_description: asset.description,
        relation_type: asset.asset_type,
        relation_source: "REFERENCE",
        thumbnail_url: asset.thumbnail_url,
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      })),
    ];
    detail.shot.current_version = nextVersion;
    detail.shot.current_version_id = version.id;
    detail.shot.updated_at = version.created_at;
    return ok({
      ...detail,
      version,
      video_prompt_preview: previewFor(version, detail.shot.assets),
      review_history: [version, ...detail.review_history],
    });
  }),
];
