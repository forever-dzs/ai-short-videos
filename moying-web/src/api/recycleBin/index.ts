import type { Page } from "@/interface/common";
import type {
  BatchRestorePayload,
  BatchRestoreResult,
  PermanentDeleteBatchResult,
  PermanentDeleteItemResult,
  PermanentDeletePayload,
  RecycleBinDetail,
  RecycleBinItem,
  RecycleBinListParams,
} from "@/interface/recycleBin";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getRecycleBin = (
  params?: RecycleBinListParams,
): Promise<Page<RecycleBinItem>> =>
  get<Page<RecycleBinItem>>(
    "/resources/recycle-bin",
    params as Record<string, unknown> | undefined,
  );

export const getRecycleBinDetail = (batchId: string): Promise<RecycleBinDetail> =>
  get<RecycleBinDetail>(`/resources/recycle-bin/${batchId}`);

export const batchRestoreResources = (
  payload: BatchRestorePayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<BatchRestoreResult> =>
  post<BatchRestoreResult>("/resources/batch-restore", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const permanentlyDeleteRecycleBinItem = (
  batchId: string,
): Promise<PermanentDeleteItemResult> =>
  request<PermanentDeleteItemResult>({
    method: "DELETE",
    url: `/resources/recycle-bin/${batchId}`,
  });

export const batchPermanentlyDeleteRecycleBin = (
  payload: PermanentDeletePayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<PermanentDeleteBatchResult> =>
  post<PermanentDeleteBatchResult>("/resources/recycle-bin/batch-delete", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });
