import { http } from "msw";
import type { Job, JobAccepted } from "@/interface/job";
import type {
  ComposeEpisodeVideoRequest,
  DownloadTicket,
  EpisodeVideo,
  VideoLibraryItem,
  VideoSegment,
} from "@/interface/video";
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

const deletedSegmentIds = new Set<string>();
const deletedEpisodeVideoIds = new Set<string>();

const accepted = (job: Job): JobAccepted => ({
  job_id: job.id,
  status: job.status,
  accepted_at: job.created_at,
});

const findVideo = (
  id: string,
): VideoSegment | EpisodeVideo | undefined =>
  db.videos.find((item) => item.id === id && !deletedSegmentIds.has(item.id)) ??
  db.episode_videos.find(
    (item) => item.id === id && !deletedEpisodeVideoIds.has(item.id),
  );

const findVideoIncludingDeleted = (
  id: string,
): VideoSegment | EpisodeVideo | undefined =>
  db.videos.find((item) => item.id === id) ??
  db.episode_videos.find((item) => item.id === id);

const scriptIdForVideo = (video: VideoSegment | EpisodeVideo): string | undefined =>
  db.episodes.find((item) => item.id === video.episode_id)?.script_id;

const videoTitle = (video: VideoSegment | EpisodeVideo): string => {
  return video.name;
};

export const videoHandlers = [
  http.get("/api/v1/projects/:projectId/videos", async ({ params, request }) => {
    await delay(340);
    const url = new URL(request.url);
    const scriptId = url.searchParams.get("script_id");
    const episodeId = url.searchParams.get("episode_id");
    const resourceType = url.searchParams.get("resource_type");
    const items: VideoLibraryItem[] = [
      ...db.videos
        .filter(
          (item) =>
            item.project_id === params.projectId &&
            !deletedSegmentIds.has(item.id) &&
            (!scriptId || scriptIdForVideo(item) === scriptId) &&
            (!episodeId || item.episode_id === episodeId),
        )
        .map((data) => ({ resource_type: "SEGMENT" as const, data })),
      ...db.episode_videos
        .filter(
          (item) =>
            item.project_id === params.projectId &&
            !deletedEpisodeVideoIds.has(item.id) &&
            (!scriptId || scriptIdForVideo(item) === scriptId) &&
            (!episodeId || item.episode_id === episodeId),
        )
        .map((data) => ({ resource_type: "EPISODE_VIDEO" as const, data })),
    ]
      .filter((item) => !resourceType || item.resource_type === resourceType)
      .sort((a, b) => b.data.created_at.localeCompare(a.data.created_at));
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 50),
      ),
    );
  }),
  http.get("/api/v1/video-library", async ({ request }) => {
    await delay(260);
    const url = new URL(request.url);
    const projectId = url.searchParams.get("project_id");
    const scriptId = url.searchParams.get("script_id");
    const episodeId = url.searchParams.get("episode_id");
    const resourceType = url.searchParams.get("resource_type");
    const items: VideoLibraryItem[] = [
      ...db.videos
        .filter(
          (item) =>
            (!projectId || item.project_id === projectId) &&
            item.status === "SUCCEEDED" &&
            Boolean(item.media_object_id) &&
            !deletedSegmentIds.has(item.id) &&
            (!scriptId || scriptIdForVideo(item) === scriptId) &&
            (!episodeId || item.episode_id === episodeId),
        )
        .map((data) => ({ resource_type: "SEGMENT" as const, data })),
      ...db.episode_videos
        .filter(
          (item) =>
            (!projectId || item.project_id === projectId) &&
            item.status === "READY" &&
            Boolean(item.media_object_id) &&
            !deletedEpisodeVideoIds.has(item.id) &&
            (!scriptId || scriptIdForVideo(item) === scriptId) &&
            (!episodeId || item.episode_id === episodeId),
        )
        .map((data) => ({ resource_type: "EPISODE_VIDEO" as const, data })),
    ]
      .filter((item) => !resourceType || item.resource_type === resourceType)
      .sort((a, b) => b.data.created_at.localeCompare(a.data.created_at));
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 50),
      ),
    );
  }),
  http.get("/api/v1/videos/:id", async ({ params }) => {
    await delay(190);
    const video = findVideo(String(params.id));
    return video ? ok(video) : fail("RESOURCE_NOT_FOUND", "视频不存在", 404);
  }),
  http.get("/api/v1/video-segments/:id", async ({ params }) => {
    await delay(190);
    const video = db.videos.find(
      (item) => item.id === params.id && !deletedSegmentIds.has(item.id),
    );
    return video ? ok(video) : fail("RESOURCE_NOT_FOUND", "视频片段不存在", 404);
  }),
  http.get("/api/v1/videos/:id/download", async ({ params }) => {
    await delay(240);
    const video = findVideo(String(params.id));
    if (!video) return fail("RESOURCE_NOT_FOUND", "视频不存在", 404);
    if (video.label_status !== "APPLIED") {
      return fail("AIGC_LABEL_FAILED", "内容标识尚未完成，暂不可下载", 403);
    }
    if ("downloadable" in video && !video.downloadable) {
      return fail("DOWNLOAD_NOT_READY", "视频暂不可下载", 409);
    }
    const ticket: DownloadTicket = {
      download_url:
        video.preview_url ??
        "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
      expires_at: new Date(Date.now() + 10 * 60_000).toISOString(),
      filename: `${videoTitle(video)}.mp4`,
      mime_type: "video/mp4",
      size_bytes: null,
    };
    return ok(ticket);
  }),
  http.delete("/api/v1/videos/:id", async ({ params }) => {
    await delay(240);
    const video = findVideo(String(params.id));
    if (!video) return fail("RESOURCE_NOT_FOUND", "视频不存在", 404);
    deletedEpisodeVideoIds.add(video.id);
    return ok({
      resource_type: "EPISODE_VIDEO" as const,
      resource_id: video.id,
      status: "DELETED" as const,
      pending_reason: null,
      error_code: null,
      message: "视频已标记软删除",
      deletion_batch_id: null,
      parent_resource_id: null,
      cascade: false,
    });
  }),
  http.delete("/api/v1/video-segments/:id", async ({ params }) => {
    await delay(240);
    const video = db.videos.find((item) => item.id === params.id);
    if (!video) return fail("RESOURCE_NOT_FOUND", "视频片段不存在", 404);
    deletedSegmentIds.add(video.id);
    return ok({
      resource_type: "VIDEO_SEGMENT" as const,
      resource_id: video.id,
      status: "DELETED" as const,
      pending_reason: null,
      error_code: null,
      message: "视频片段已标记软删除",
      deletion_batch_id: null,
      parent_resource_id: null,
      cascade: false,
    });
  }),
  http.post("/api/v1/videos/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const video = findVideoIncludingDeleted(String(params.id));
    if (!video) return fail("RESOURCE_NOT_FOUND", "视频不存在", 404);
    if (db.episode_videos.some((item) => item.id === video.id)) {
      deletedEpisodeVideoIds.delete(video.id);
    }
    const result = {
      resource_type: "EPISODE_VIDEO" as const,
      resource_id: video.id,
      status: "RESTORED" as const,
      error_code: null,
      message: "视频已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
  http.post("/api/v1/video-segments/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const video = db.videos.find((item) => item.id === params.id);
    if (!video) return fail("RESOURCE_NOT_FOUND", "视频片段不存在", 404);
    deletedSegmentIds.delete(video.id);
    const result = {
      resource_type: "VIDEO_SEGMENT" as const,
      resource_id: video.id,
      status: "RESTORED" as const,
      error_code: null,
      message: "视频片段已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
  http.get("/api/v1/video-batches/:id", async ({ params }) => {
    await delay(180);
    const batch = db.video_batches.find((item) => item.id === params.id);
    return batch
      ? ok(batch)
      : fail("RESOURCE_NOT_FOUND", "生成批次不存在", 404);
  }),
  http.get("/api/v1/video-batches/:id/segments", async ({ params }) => {
    await delay(180);
    const rows = db.videos.filter(
      (item) =>
        item.generation_batch_id === params.id &&
        !deletedSegmentIds.has(item.id),
    );
    return ok(paginate(rows, 1, 100));
  }),
  http.post("/api/v1/video-batches/:id/compose", async ({ params, request }) => {
    await delay(420);
    const payload = await jsonBody<ComposeEpisodeVideoRequest>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const batch = db.video_batches.find((item) => item.id === params.id);
    if (!batch) return fail("RESOURCE_NOT_FOUND", "生成批次不存在", 404);
    const segments = db.videos.filter((item) =>
      payload.segment_ids.includes(item.id),
    );
    if (
      segments.length !== payload.segment_ids.length ||
      segments.some(
        (item) =>
          item.generation_batch_id !== batch.id ||
          item.episode_id !== batch.episode_id,
      )
    ) {
      return fail(
        "VALIDATION_ERROR",
        "合成片段必须属于同一剧集与同一批次",
        422,
      );
    }
    const job: Job = {
      id: newId("job"),
      project_id: batch.project_id,
      job_type: "COMPOSE_EPISODE_VIDEO",
      status: "RUNNING",
      progress: 4,
      stage: "已接收集成任务",
      waiting_reason: null,
      attempt_no: 1,
      max_attempts: 3,
      parent_job_id: null,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      input_summary: {
        batch_id: batch.id,
        episode_id: batch.episode_id,
        segment_count: segments.length,
      },
      error_code: null,
      error_message: null,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      finished_at: null,
    };
    addMockJob(job);
    const result = accepted(job);
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
];
