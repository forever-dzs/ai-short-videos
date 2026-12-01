import { http, HttpResponse } from "msw";
import type { DeleteResult, RestoreResult } from "@/interface/common";
import type { GenerateAssetImagePayload } from "@/interface/shot";
import { db } from "@/mock/data/db";
import { addMockJob } from "@/mock/data/runtime";
import {
  delay,
  fail,
  idempotencyGuard,
  jsonBody,
  newId,
  ok,
  paginate,
  readNumber,
  rememberIdempotency,
} from "@/mock/utils";

const deletedAssets = new Set<string>();

export const assetHandlers = [
  http.get("/api/v1/assets", async ({ request }) => {
    await delay(320);
    const url = new URL(request.url);
    const shotId = url.searchParams.get("shot_id");
    const keyword = (url.searchParams.get("keyword") ?? "").trim().toLowerCase();
    const scriptId = url.searchParams.get("script_id");
    const projectId = url.searchParams.get("project_id");
    const assetType = url.searchParams.get("asset_type");
    const hasImage = url.searchParams.get("has_image") === "true";
    const referencedIds = shotId
      ? new Set(
          db.shots
            .find((shot) => shot.id === shotId)
            ?.assets.map((item) => item.asset_id) ?? [],
        )
      : null;
    const items = db.assets.filter((asset) => {
      if (deletedAssets.has(asset.id)) return false;
      if (referencedIds && !referencedIds.has(asset.id)) return false;
      if (scriptId && asset.source_script_id !== scriptId) return false;
      if (projectId && asset.project_id !== projectId) return false;
      if (assetType && asset.asset_type !== assetType) return false;
      if (
        hasImage &&
        !db.asset_versions.some(
          (version) => version.asset_id === asset.id && version.media_object_id,
        )
      ) {
        return false;
      }
      if (
        keyword &&
        !`${asset.name} ${asset.description ?? ""}`.toLowerCase().includes(keyword)
      ) {
        return false;
      }
      return true;
    });
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 20),
      ),
    );
  }),
  http.get("/api/v1/assets/export", async ({ request }) => {
    await delay(360);
    const url = new URL(request.url);
    const assetType = url.searchParams.get("asset_type");
    const items = db.assets.filter(
      (asset) => !deletedAssets.has(asset.id) && (!assetType || asset.asset_type === assetType),
    );
    if (items.length > 200) {
      return fail("EXPORT_LIMIT_EXCEEDED", "导出数量超过上限", 413);
    }
    const rows = [
      ["id", "name", "asset_type", "reference_count", "current_version"],
      ...items.map((asset) => [
        asset.id,
        asset.name,
        asset.asset_type,
        String(asset.reference_count),
        String(asset.current_version),
      ]),
    ];
    const csv = `\uFEFF${rows.map((row) => row.join(",")).join("\n")}`;
    return new HttpResponse(csv, {
      headers: {
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition": 'attachment; filename="moying-assets.csv"',
      },
    });
  }),
  http.get("/api/v1/assets/:id", async ({ params }) => {
    await delay(190);
    const asset = db.assets.find((item) => item.id === params.id);
    return asset ? ok(asset) : fail("RESOURCE_NOT_FOUND", "资产不存在", 404);
  }),
  http.post("/api/v1/assets", async ({ request }) => {
    await delay(260);
    const payload = await jsonBody<{
      project_id: string;
      source_script_id: string | null;
      asset_type: "CHARACTER" | "SCENE" | "PROP";
      name: string;
      description: string | null;
      prompt: string | null;
      metadata: Record<string, unknown>;
    }>(request);
    const asset = {
      id: newId("asset"),
      project_id: payload.project_id,
      source_script_id: payload.source_script_id,
      script_title: null,
      asset_type: payload.asset_type,
      name: payload.name,
      description: payload.description,
      current_version: 1,
      current_version_id: newId("asset-version"),
      reference_count: 0,
      thumbnail_url: null,
      status: "ACTIVE" as const,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    db.assets.unshift(asset);
    db.asset_versions.unshift({
      id: asset.current_version_id,
      asset_id: asset.id,
      version: 1,
      prompt: payload.prompt ?? "",
      media_object_id: null,
      metadata: payload.metadata,
      generation_job_id: null,
      thumbnail_url: "",
      width: null,
      height: null,
      created_at: asset.created_at,
    });
    return ok(asset, 201);
  }),
  http.put("/api/v1/assets/:id", async ({ params, request }) => {
    await delay(220);
    const asset = db.assets.find((item) => item.id === params.id);
    if (!asset) return fail("RESOURCE_NOT_FOUND", "资产不存在", 404);
    const payload = await jsonBody<{ name?: string; description?: string | null }>(request);
    if (payload.name !== undefined) asset.name = payload.name;
    if (payload.description !== undefined) asset.description = payload.description;
    asset.updated_at = new Date().toISOString();
    return ok(asset);
  }),
  http.get("/api/v1/assets/:id/versions", async ({ params }) => {
    await delay(210);
    const items = db.asset_versions
      .filter((item) => item.asset_id === params.id)
      .sort((a, b) => b.version - a.version);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
  http.get("/api/v1/assets/:id/references", async ({ params }) => {
    await delay(230);
    const references = db.shots.flatMap((shot) => {
      const ref = shot.assets.find((item) => item.asset_id === params.id);
      if (!ref) return [];
      const episode = db.episodes.find((item) => item.id === shot.episode_id);
      if (!episode) return [];
      return [
        {
          shot_id: shot.id,
          episode_id: episode.id,
          episode_no: episode.episode_no,
          shot_no: shot.shot_no,
          asset_version_id: ref.asset_version_id,
        },
      ];
    });
    return ok(references);
  }),
  http.delete("/api/v1/assets/:id", async ({ params, request }) => {
    await delay(260);
    const asset = db.assets.find((item) => item.id === params.id);
    if (!asset) return fail("RESOURCE_NOT_FOUND", "资产不存在", 404);
    const confirm =
      new URL(request.url).searchParams.get("confirm_preserve_references") === "true";
    if (asset.reference_count > 0 && !confirm) {
      return fail(
        "ASSET_IN_USE",
        `资产被 ${asset.reference_count} 个镜头引用；确认保留历史引用后可软删除`,
        409,
        { details: { reference_count: asset.reference_count } },
      );
    }
    deletedAssets.add(asset.id);
    const result: DeleteResult = {
      resource_type: "ASSET",
      resource_id: asset.id,
      status: "DELETED",
      pending_reason: null,
      error_code: null,
      message: "已标记软删除，历史引用与产物保留",
      deletion_batch_id: newId("deletion"),
      parent_resource_id: null,
      cascade: false,
    };
    return ok(result);
  }),
  http.post("/api/v1/assets/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const asset = db.assets.find((item) => item.id === params.id);
    if (!asset) return fail("RESOURCE_NOT_FOUND", "资产不存在", 404);
    deletedAssets.delete(asset.id);
    const result: RestoreResult = {
      resource_type: "ASSET",
      resource_id: asset.id,
      status: "RESTORED",
      error_code: null,
      message: "资产已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
  http.post("/api/v1/assets/:id/generate-image", async ({ params, request }) => {
    await delay(420);
    const payload = await jsonBody<GenerateAssetImagePayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const asset = db.assets.find((item) => item.id === params.id);
    if (!asset) return fail("RESOURCE_NOT_FOUND", "资产不存在", 404);
    const job = {
      id: newId("job"),
      project_id: asset.project_id,
      job_type: "IMAGE_GENERATION",
      status: "RUNNING" as const,
      progress: 5,
      stage: "已接收资产图任务",
      waiting_reason: null,
      attempt_no: 1,
      max_attempts: 3,
      parent_job_id: null,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      input_summary: {
        asset_id: asset.id,
        asset_version_id: asset.current_version_id,
        asset_type: asset.asset_type,
      },
      error_code: null,
      error_message: null,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      finished_at: null,
    };
    addMockJob(job);
    const accepted = {
      job_id: job.id,
      status: job.status,
      accepted_at: job.created_at,
    };
    rememberIdempotency(guard.key, guard.fingerprint, accepted, 202);
    return ok(accepted, 202);
  }),
];
