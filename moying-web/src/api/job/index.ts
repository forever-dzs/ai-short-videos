import type { Page } from "@/interface/common";
import type { CostRecord } from "@/interface/cost";
import type {
  BatchJobPayload,
  BatchJobResult,
  Job,
  JobAccepted,
  JobAttempt,
  JobCompensationResult,
  JobListParams,
  JobStats,
} from "@/interface/job";
import { createIdempotencyKey, get, post } from "@/http";

export const getJobs = (params?: JobListParams): Promise<Page<Job>> =>
  get<Page<Job>>("/jobs", params as Record<string, unknown> | undefined);

export const getJob = (id: string, signal?: AbortSignal): Promise<Job> =>
  get<Job>(`/jobs/${id}`, undefined, signal);

export const getActiveJobs = (params: {
  script_id?: string;
  episode_id?: string;
  project_id?: string;
}): Promise<Job[]> => get<Job[]>("/jobs/active", params);

export const getJobAttempts = (id: string): Promise<Page<JobAttempt>> =>
  get<Page<JobAttempt>>(`/jobs/${id}/attempts`, {
    page: 1,
    page_size: 100,
  });

export const cancelJob = (id: string): Promise<Job> =>
  post<Job>(`/jobs/${id}/cancel`);

export const retryJob = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/jobs/${id}/retry`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const batchCancelJobs = (
  payload: BatchJobPayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<BatchJobResult> =>
  post<BatchJobResult>("/jobs/batch-cancel", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const batchRetryJobs = (
  payload: BatchJobPayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<BatchJobResult> =>
  post<BatchJobResult>("/jobs/batch-retry", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const getJobCosts = (id: string): Promise<CostRecord[]> =>
  get<Page<CostRecord>>(`/jobs/${id}/costs`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const getJobStats = (): Promise<JobStats> => get<JobStats>("/jobs/stats");

export const getJobEvents = (
  afterId: string,
  jobId?: string,
): Promise<JobCompensationResult> =>
  get<{
    items: Array<{
      event_id: number;
      event: string;
      data: JobCompensationResult["items"][number]["data"];
      created_at: string;
    }>;
    next_after_id: number;
    has_more: boolean;
  }>("/jobs/events", {
    after_id: afterId,
    ...(jobId ? { job_id: jobId } : {}),
  }).then((result) => ({
    items: result.items.map((item) => ({
      id: String(item.event_id),
      event: item.event,
      data: item.data,
    })),
    next_after_id: String(result.next_after_id),
    has_more: result.has_more,
  }));

