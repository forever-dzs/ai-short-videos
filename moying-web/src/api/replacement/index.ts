import type { Page } from "@/interface/common";
import type {
  ReplacementDeleteResult,
  ReplacementHistoryItem,
  ReplacementRestoreResult,
} from "@/interface/replacement";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getReplacementHistory = (
  projectId: string,
  params?: {
    script_id?: string;
    episode_id?: string;
    page?: number;
    page_size?: number;
  },
): Promise<Page<ReplacementHistoryItem>> =>
  get<Page<ReplacementHistoryItem>>(
    `/projects/${projectId}/replacement-history`,
    params as Record<string, unknown> | undefined,
  );

export const restoreReplacementHistory = (
  batchId: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<ReplacementRestoreResult> =>
  post<ReplacementRestoreResult>(
    `/replacement-history/${batchId}/restore`,
    undefined,
    { headers: { "Idempotency-Key": idempotencyKey } },
  );

export const deleteReplacementHistory = (
  batchId: string,
): Promise<ReplacementDeleteResult> =>
  request<ReplacementDeleteResult>({
    method: "DELETE",
    url: `/replacement-history/${batchId}`,
  });
