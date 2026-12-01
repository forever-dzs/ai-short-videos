import { http } from "msw";
import type {
  BatchDeleteItem,
  BatchDeleteRequest,
  BatchDeleteResult,
  DeleteResult,
  ResourceType,
  RestoreResult,
} from "@/interface/common";
import { db } from "@/mock/data/db";
import {
  delay,
  fail,
  idempotencyGuard,
  jsonBody,
  newId,
  ok,
  rememberIdempotency,
} from "@/mock/utils";

const activeJobStatuses = [
  "PENDING",
  "QUEUED",
  "RUNNING",
  "WAITING_PROVIDER",
  "WAITING_REVIEW",
  "CANCELLING",
];

const findResource = (item: BatchDeleteItem) => {
  if (item.resource_type === "PROJECT") {
    return db.projects.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "SCRIPT") {
    return db.scripts.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "EPISODE") {
    return db.episodes.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "SHOT") {
    return db.shots.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "ASSET") {
    return db.assets.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "VIDEO_GENERATION_BATCH") {
    return db.video_batches.find((resource) => resource.id === item.resource_id);
  }
  if (item.resource_type === "VIDEO_SEGMENT") {
    return db.videos.find((resource) => resource.id === item.resource_id);
  }
  return db.episode_videos.find((resource) => resource.id === item.resource_id);
};

const projectIdFor = (resource: object): string | null => {
  if ("project_id" in resource && typeof resource.project_id === "string") {
    return resource.project_id;
  }
  return null;
};

const reject = (
  item: BatchDeleteItem,
  deletionBatchId: string,
  errorCode: string,
  message: string,
): DeleteResult => ({
  resource_type: item.resource_type,
  resource_id: item.resource_id,
  status: "REJECTED",
  pending_reason: null,
  error_code: errorCode,
  message,
  deletion_batch_id: deletionBatchId,
  parent_resource_id: null,
  cascade: false,
});

const deleteOne = (
  item: BatchDeleteItem,
  deletionBatchId: string,
): DeleteResult => {
  const resource = findResource(item);
  if (!resource) {
    return reject(
      item,
      deletionBatchId,
      "RESOURCE_NOT_FOUND",
      "资源不存在",
    );
  }
  const asset =
    item.resource_type === "ASSET"
      ? db.assets.find((entry) => entry.id === item.resource_id)
      : null;
  if (
    asset &&
    asset.reference_count > 0 &&
    item.confirm_preserve_references !== true
  ) {
    return reject(
      item,
      deletionBatchId,
      "ASSET_IN_USE",
      `资产被 ${asset.reference_count} 个镜头引用；确认保留历史引用后可软删除`,
    );
  }
  const projectId = projectIdFor(resource);
  const hasActiveJob = db.jobs.some(
    (job) =>
      activeJobStatuses.includes(job.status) &&
      (!projectId || job.project_id === projectId),
  );
  if (hasActiveJob) {
    return {
      resource_type: item.resource_type,
      resource_id: item.resource_id,
      status: "PENDING",
      pending_reason: "WAITING_JOB_CANCELLATION",
      error_code: null,
      message: "等待关联任务取消后继续删除",
      deletion_batch_id: deletionBatchId,
      parent_resource_id: null,
      cascade: false,
    };
  }
  if ("deleted_at" in resource) {
    resource.deleted_at = new Date().toISOString();
  }
  return {
    resource_type: item.resource_type,
    resource_id: item.resource_id,
    status: "DELETED",
    pending_reason: null,
    error_code: null,
    message: "已标记软删除",
    deletion_batch_id: deletionBatchId,
    parent_resource_id: null,
    cascade: false,
  };
};

const batchResult = (items: DeleteResult[]): BatchDeleteResult => ({
  items,
  summary: {
    total_count: items.length,
    deleted_count: items.filter((item) => item.status === "DELETED").length,
    rejected_count: items.filter((item) => item.status === "REJECTED").length,
    pending_count: items.filter((item) => item.status === "PENDING").length,
  },
});

const resourceTypes: ResourceType[] = [
  "PROJECT",
  "SCRIPT",
  "EPISODE",
  "SHOT",
  "ASSET",
  "VIDEO_GENERATION_BATCH",
  "VIDEO_SEGMENT",
  "EPISODE_VIDEO",
];

export const resourceHandlers = [
  http.post("/api/v1/resources/batch-delete", async ({ request }) => {
    await delay(520);
    const payload = await jsonBody<BatchDeleteRequest>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    if (!Array.isArray(payload.items) || payload.items.length < 1 || payload.items.length > 100) {
      return fail("VALIDATION_ERROR", "批量删除必须包含 1–100 项", 422);
    }
    if (payload.items.some((item) => !resourceTypes.includes(item.resource_type))) {
      return fail("VALIDATION_ERROR", "资源类型不受支持", 422);
    }
    const keys = payload.items.map(
      (item) => `${item.resource_type}:${item.resource_id}`,
    );
    if (new Set(keys).size !== keys.length) {
      return fail("VALIDATION_ERROR", "批量删除项不能重复", 422);
    }
    const deletionBatchId = newId("deletion");
    const result = batchResult(
      payload.items.map((item) => deleteOne(item, deletionBatchId)),
    );
    rememberIdempotency(
      guard.key,
      guard.fingerprint,
      result,
      200,
    );
    return ok(result);
  }),
  http.post("/api/v1/resources/restore", async ({ request }) => {
    await delay(260);
    const payload = await jsonBody<{
      resource_type: ResourceType;
      resource_id: string;
    }>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const result: RestoreResult = {
      resource_type: payload.resource_type,
      resource_id: payload.resource_id,
      status: "RESTORED",
      error_code: null,
      message: "已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
];
