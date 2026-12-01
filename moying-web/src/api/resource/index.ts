import type {
  BatchDeleteRequest,
  BatchDeleteResult,
  ResourceType,
  RestoreResult,
  UUID,
} from "@/interface/common";
import { createIdempotencyKey, post } from "@/http";

/**
 * 批量软删除，逐项返回 DELETED / REJECTED / PENDING。
 * @param payload 1-100 个去重后的删除项
 * @param idempotencyKey 单次用户操作复用的幂等键
 * @throws ApiError 批量请求失败或幂等键被复用
 */
export const batchDeleteResources = (
  payload: BatchDeleteRequest,
  idempotencyKey = createIdempotencyKey(),
): Promise<BatchDeleteResult> => {
  const uniqueItems = [
    ...new Map(
      payload.items.map((item) => [
        `${item.resource_type}:${item.resource_id}`,
        item,
      ]),
    ).values(),
  ];
  if (uniqueItems.length < 1 || uniqueItems.length > 100) {
    return Promise.reject({
      code: "VALIDATION_ERROR",
      message: "批量删除必须包含 1–100 个去重后的资源",
      retryable: false,
    });
  }
  return post<BatchDeleteResult>(
    "/resources/batch-delete",
    { items: uniqueItems },
    { headers: { "Idempotency-Key": idempotencyKey } },
  );
};

export const restoreResource = (
  resourceType: ResourceType,
  resourceId: UUID,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> => {
  const paths: Record<ResourceType, string> = {
    PROJECT: `/projects/${resourceId}/restore`,
    SCRIPT: `/scripts/${resourceId}/restore`,
    EPISODE: `/episodes/${resourceId}/restore`,
    SHOT: `/shots/${resourceId}/restore`,
    ASSET: `/assets/${resourceId}/restore`,
    VIDEO_GENERATION_BATCH: `/video-batches/${resourceId}/restore`,
    VIDEO_SEGMENT: `/video-segments/${resourceId}/restore`,
    EPISODE_VIDEO: `/videos/${resourceId}/restore`,
  };
  return post<RestoreResult>(paths[resourceType], undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });
};
