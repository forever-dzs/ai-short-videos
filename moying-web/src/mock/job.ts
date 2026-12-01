import { http, HttpResponse } from "msw";
import type {
  BatchJobPayload,
  BatchJobResult,
  Job,
  JobAccepted,
  JobCompensationResult,
  JobEvent,
  JobStats,
} from "@/interface/job";
import type { JobStatus } from "@/interface/enums";
import { db } from "@/mock/data/db";
import { nextEventId, tickMockJobs } from "@/mock/data/runtime";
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

const activeStatuses: JobStatus[] = [
  "PENDING",
  "QUEUED",
  "RUNNING",
  "WAITING_PROVIDER",
  "WAITING_REVIEW",
  "CANCELLING",
];

const eventNameForStatus = (status: JobStatus): string => {
  if (status === "SUCCEEDED") return "job.succeeded";
  if (status === "FAILED") return "job.failed";
  if (status === "CANCELLED") return "job.cancelled";
  if (status === "CANCELLING") return "job.cancelling";
  if (status === "WAITING_REVIEW") return "job.waiting_review";
  if (status === "RUNNING" || status === "WAITING_PROVIDER") return "job.progress";
  if (status === "QUEUED") return "job.queued";
  return "job.created";
};

const toEvent = (job: Job, id = nextEventId()): JobEvent => ({
  id,
  event: eventNameForStatus(job.status),
  data: {
    job_id: job.id,
    project_id: job.project_id,
    status: job.status,
    progress: job.progress,
    stage: job.stage ?? undefined,
    waiting_reason: job.waiting_reason,
    error_code: job.error_code,
    ts: new Date().toISOString(),
  },
});

const accepted = (job: Job): JobAccepted => ({
  job_id: job.id,
  status: job.status,
  accepted_at: new Date().toISOString(),
});

export const jobHandlers = [
  http.get("/api/v1/events/stream", ({ request }) => {
    if (!request.headers.get("Authorization")) {
      return fail("INVALID_ACCESS_TOKEN", "Access Token 缺失", 401);
    }
    const encoder = new TextEncoder();
    let timer = 0;
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        const emit = () => {
          tickMockJobs();
          db.jobs.slice(0, 8).forEach((job) => {
            const event = toEvent(job);
            controller.enqueue(
              encoder.encode(
                `id: ${event.id}\nevent: ${event.event}\ndata: ${JSON.stringify(event.data)}\n\n`,
              ),
            );
          });
        };
        emit();
        timer = window.setInterval(emit, 1600);
      },
      cancel() {
        window.clearInterval(timer);
      },
    });
    return new HttpResponse(stream, {
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        Connection: "keep-alive",
      },
    });
  }),
  http.get("/api/v1/jobs/events", async ({ request }) => {
    await delay(220);
    const url = new URL(request.url);
    const afterId = Number(url.searchParams.get("after_id") ?? "0");
    if (afterId > 0 && afterId < 900) {
      return fail("EVENT_CURSOR_EXPIRED", "事件游标已过期", 410);
    }
    const jobId = url.searchParams.get("job_id");
    const items = db.jobs
      .filter((job) => !jobId || job.id === jobId)
      .map((job) => toEvent(job))
      .filter((event) => Number(event.id) > afterId);
    const result: JobCompensationResult = {
      items,
      next_after_id: items.at(-1)?.id ?? null,
      has_more: false,
    };
    return ok(result);
  }),
  http.get("/api/v1/jobs", async ({ request }) => {
    tickMockJobs();
    await delay(260);
    const url = new URL(request.url);
    const status = url.searchParams.get("status");
    const failedOnly = url.searchParams.get("failed_only") === "true";
    const createdFrom = url.searchParams.get("created_from");
    const createdTo = url.searchParams.get("created_to");
    const items = db.jobs
      .filter(
        (job) =>
          (!status || job.status === status) &&
          (!failedOnly || job.status === "FAILED") &&
          (!createdFrom || job.created_at >= createdFrom) &&
          (!createdTo || job.created_at <= createdTo),
      )
      .sort((a, b) => b.created_at.localeCompare(a.created_at));
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 20),
      ),
    );
  }),
  http.get("/api/v1/jobs/stats", async () => {
    tickMockJobs();
    await delay(220);
    const currency = "CNY";
    const todayCost = db.costs.reduce((sum, cost) => sum + cost.amount, 0);
    const stats: JobStats = {
      total_count: db.jobs.length,
      running_count: db.jobs.filter((job) => job.status === "RUNNING").length,
      queued_count: db.jobs.filter((job) => job.status === "QUEUED").length,
      pending_count: db.jobs.filter((job) => job.status === "PENDING").length,
      waiting_provider_count: db.jobs.filter(
        (job) => job.status === "WAITING_PROVIDER",
      ).length,
      waiting_review_count: db.jobs.filter(
        (job) => job.status === "WAITING_REVIEW",
      ).length,
      failed_today_count: db.jobs.filter((job) => job.status === "FAILED").length,
      today_cost: {
        by_currency: [
          {
            currency,
            amount: todayCost,
            estimated_amount: db.costs
              .filter((cost) => cost.source === "ESTIMATED")
              .reduce((sum, cost) => sum + cost.amount, 0),
            provider_reported_amount: db.costs
              .filter((cost) => cost.source === "PROVIDER_REPORTED")
              .reduce((sum, cost) => sum + cost.amount, 0),
          },
        ],
      },
    };
    return ok(stats);
  }),
  http.get("/api/v1/jobs/active", async ({ request }) => {
    await delay(180);
    const url = new URL(request.url);
    const scriptId = url.searchParams.get("script_id");
    const episodeId = url.searchParams.get("episode_id");
    const episodeIds = new Set(
      db.episodes
        .filter(
          (episode) =>
            episode.id === episodeId ||
            (scriptId && episode.script_id === scriptId),
        )
        .map((episode) => episode.id),
    );
    const shotIds = new Set(
      db.shots
        .filter((shot) => episodeIds.has(shot.episode_id))
        .map((shot) => shot.id),
    );
    const items = db.jobs.filter((job) => {
      if (!activeStatuses.includes(job.status)) return false;
      const summary = job.input_summary;
      return (
        (typeof summary.episode_id === "string" &&
          episodeIds.has(summary.episode_id)) ||
        (typeof summary.shot_id === "string" && shotIds.has(summary.shot_id))
      );
    });
    return ok(items);
  }),
  http.get("/api/v1/jobs/:id", async ({ params }) => {
    tickMockJobs();
    await delay(180);
    const job = db.jobs.find((item) => item.id === params.id);
    return job ? ok(job) : fail("RESOURCE_NOT_FOUND", "任务不存在", 404);
  }),
  http.get("/api/v1/jobs/:id/attempts", async ({ params }) => {
    await delay(160);
    const job = db.jobs.find((item) => item.id === params.id);
    if (!job) return fail("RESOURCE_NOT_FOUND", "任务不存在", 404);
    const items = Array.from({ length: Math.max(1, job.attempt_no) }, (_, index) => ({
      id: `${job.id}-attempt-${index + 1}`,
      job_id: job.id,
      attempt_no: index + 1,
      worker_id: index + 1 === job.attempt_no ? "mock-worker" : null,
      status:
        job.status === "FAILED" && index + 1 === job.attempt_no
          ? "FAILED"
          : "SUCCEEDED",
      stage: job.stage,
      error_code: job.status === "FAILED" ? job.error_code : null,
      error_message: job.status === "FAILED" ? job.error_message : null,
      started_at: job.started_at,
      finished_at: job.finished_at,
      created_at: job.created_at,
    }));
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
  http.post("/api/v1/jobs/:id/cancel", async ({ params }) => {
    await delay(300);
    const job = db.jobs.find((item) => item.id === params.id);
    if (!job) return fail("RESOURCE_NOT_FOUND", "任务不存在", 404);
    if (!activeStatuses.includes(job.status)) {
      return fail("JOB_NOT_CANCELLABLE", "任务已进入终态", 409);
    }
    job.status = "CANCELLING";
    job.stage = "等待安全停止点";
    job.waiting_reason = "正在请求供应商停止任务";
    return ok(job);
  }),
  http.post("/api/v1/jobs/:id/retry", async ({ params, request }) => {
    await delay(320);
    const guard = idempotencyGuard(request, { job_id: params.id });
    if (guard.replay) return guard.replay;
    const job = db.jobs.find((item) => item.id === params.id);
    if (!job) return fail("RESOURCE_NOT_FOUND", "任务不存在", 404);
    if (!job.retryable) {
      return fail("JOB_NOT_RETRYABLE", "当前任务不可重试", 409);
    }
    const retryId = newId("job");
    const retry: Job = {
      ...job,
      id: retryId,
      status: "QUEUED",
      progress: 0,
      stage: "排队中",
      waiting_reason: "重试任务已进入队列",
      attempt_no: job.attempt_no + 1,
      parent_job_id: job.id,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      error_code: null,
      error_message: null,
      created_at: new Date().toISOString(),
      started_at: null,
      finished_at: null,
    };
    job.retryable = false;
    job.has_retry_child = true;
    job.retry_child_job_id = retryId;
    db.jobs.unshift(retry);
    const result = accepted(retry);
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.post("/api/v1/jobs/batch-cancel", async ({ request }) => {
    await delay(320);
    const payload = await jsonBody<BatchJobPayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const result: BatchJobResult = {
      items: payload.job_ids.map((jobId) => {
        const job = db.jobs.find((item) => item.id === jobId);
        if (!job) {
          return {
            job_id: jobId,
            success: false,
            job: null,
            error_code: "RESOURCE_NOT_FOUND",
            message: "任务不存在",
          };
        }
        if (!activeStatuses.includes(job.status)) {
          return {
            job_id: jobId,
            success: false,
            job,
            error_code: "RESOURCE_STATE_CONFLICT",
            message: "终态任务不能取消",
          };
        }
        if (job.status !== "CANCELLING") {
          job.status = "CANCELLING";
          job.stage = "等待安全停止点";
        }
        return {
          job_id: jobId,
          success: true,
          job,
          error_code: null,
          message: "取消请求已提交",
        };
      }),
    };
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.post("/api/v1/jobs/batch-retry", async ({ request }) => {
    await delay(320);
    const payload = await jsonBody<BatchJobPayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const result: BatchJobResult = {
      items: payload.job_ids.map((jobId) => {
        const job = db.jobs.find((item) => item.id === jobId);
        if (!job || !job.retryable) {
          return {
            job_id: jobId,
            success: false,
            job: null,
            error_code: job ? "JOB_NOT_RETRYABLE" : "RESOURCE_NOT_FOUND",
            message: job ? "当前任务不可重试" : "任务不存在",
          };
        }
        const retryId = newId("job");
        const retry: Job = {
          ...job,
          id: retryId,
          status: "QUEUED",
          progress: 0,
          stage: "排队中",
          attempt_no: job.attempt_no + 1,
          parent_job_id: job.id,
          retryable: false,
          has_retry_child: false,
          retry_child_job_id: null,
          error_code: null,
          error_message: null,
          created_at: new Date().toISOString(),
          started_at: null,
          finished_at: null,
        };
        job.retryable = false;
        job.has_retry_child = true;
        job.retry_child_job_id = retryId;
        db.jobs.unshift(retry);
        return {
          job_id: jobId,
          success: true,
          job: retry,
          error_code: null,
          message: "重试任务已创建",
        };
      }),
    };
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.get("/api/v1/jobs/:id/costs", async ({ params }) => {
    await delay(180);
    const items = db.costs.filter((item) => item.job_id === params.id);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
];
