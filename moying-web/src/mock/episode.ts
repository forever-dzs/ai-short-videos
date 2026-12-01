import { http } from "msw";
import type {
  Episode,
  SaveEpisodePayload,
  SplitShotsPayload,
} from "@/interface/episode";
import type { Job, JobAccepted } from "@/interface/job";
import type { GenerateEpisodeVideoRequest } from "@/interface/video";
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

const deletedEpisodes = new Map<string, Episode>();

const accepted = (job: Job): JobAccepted => ({
  job_id: job.id,
  status: job.status,
  accepted_at: job.created_at,
});

export const episodeHandlers = [
  http.get("/api/v1/scripts/:scriptId/episodes", async ({ params, request }) => {
    await delay(280);
    const url = new URL(request.url);
    const items = db.episodes.filter(
      (item) => item.script_id === params.scriptId,
    );
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 20),
      ),
    );
  }),
  http.get("/api/v1/episodes/:id", async ({ params }) => {
    await delay(210);
    const episode = db.episodes.find((item) => item.id === params.id);
    return episode
      ? ok(episode)
      : fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
  }),
  http.put("/api/v1/episodes/:id", async ({ params, request }) => {
    await delay(360);
    const episode = db.episodes.find((item) => item.id === params.id);
    if (!episode) return fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
    const payload = await jsonBody<SaveEpisodePayload>(request);
    if (window.localStorage.getItem("moying:force-version-conflict") === "1") {
      window.localStorage.removeItem("moying:force-version-conflict");
      const current = db.episode_versions
        .filter((item) => item.episode_id === episode.id)
        .sort((a, b) => b.version - a.version)[0];
      return fail(
        "VERSION_CONFLICT",
        "剧集已在其他位置更新",
        409,
        {
          details: {
            current_version: current?.version ?? 1,
          },
        },
      );
    }
    const currentVersion = db.episode_versions
      .filter((item) => item.episode_id === episode.id)
      .sort((a, b) => b.version - a.version)[0];
    if (currentVersion && payload.base_version !== currentVersion.version) {
      return fail(
        "VERSION_CONFLICT",
        "剧集已在其他位置更新",
        409,
        {
          details: {
            current_version: currentVersion.version,
          },
        },
      );
    }
    episode.target_duration_sec = payload.target_duration_sec;
    episode.current_version = (currentVersion?.version ?? 0) + 1;
    episode.updated_at = new Date().toISOString();
    const nextVersion = (currentVersion?.version ?? 0) + 1;
    db.episode_versions.push({
      id: newId("episode-version"),
      episode_id: episode.id,
      version: nextVersion,
      content_markdown: payload.content_markdown,
      content_json: {},
      content_hash: `mock-episode-hash-${episode.id}-${nextVersion}`,
      target_duration_sec: payload.target_duration_sec,
      source_script_version_id: null,
      created_at: episode.updated_at,
    });
    return ok(episode);
  }),
  http.get("/api/v1/episodes/:id/versions", async ({ params }) => {
    await delay(180);
    const items = db.episode_versions
      .filter((item) => item.episode_id === params.id)
      .sort((a, b) => b.version - a.version);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
  http.post("/api/v1/episodes/:id/split-shots", async ({ params, request }) => {
    await delay(420);
    const payload = await jsonBody<SplitShotsPayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const episode = db.episodes.find((item) => item.id === params.id);
    if (!episode) return fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
    const script = db.scripts.find((item) => item.id === episode.script_id);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    const job: Job = {
      id: newId("job"),
      project_id: script.project_id,
      job_type: "SPLIT_SHOTS",
      status: "RUNNING" as const,
      progress: 8,
      stage: "分析剧情节奏",
      waiting_reason: null,
      attempt_no: 1,
      max_attempts: 3,
      parent_job_id: null,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      input_summary: { episode_id: episode.id, ...payload },
      error_code: null,
      error_message: null,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      finished_at: null,
    };
    addMockJob(job);
    episode.status = "SPLITTING_SHOTS";
    const result = accepted(job);
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.post("/api/v1/episodes/:id/generate-video", async ({ params, request }) => {
    await delay(440);
    const payload = await jsonBody<GenerateEpisodeVideoRequest>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const episode = db.episodes.find((item) => item.id === params.id);
    if (!episode) return fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
    const script = db.scripts.find((item) => item.id === episode.script_id);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    const job: Job = {
      id: newId("job"),
      project_id: script.project_id,
      job_type: "VIDEO_GENERATION_BATCH",
      status: "RUNNING",
      progress: 5,
      stage: "已接收整集视频任务",
      waiting_reason: null,
      attempt_no: 1,
      max_attempts: 3,
      parent_job_id: null,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      input_summary: {
        episode_id: episode.id,
        aspect_ratio: payload.aspect_ratio,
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
  http.delete("/api/v1/episodes/:id", async ({ params }) => {
    await delay(220);
    const episode = db.episodes.find((item) => item.id === params.id);
    if (!episode) return fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
    deletedEpisodes.set(episode.id, episode);
    db.episodes.splice(db.episodes.indexOf(episode), 1);
    return new Response(null, { status: 204 });
  }),
  http.post("/api/v1/episodes/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const episode = deletedEpisodes.get(params.id as string);
    if (!episode) return fail("RESOURCE_NOT_FOUND", "剧集不存在", 404);
    deletedEpisodes.delete(episode.id);
    db.episodes.unshift(episode);
    const result = {
      resource_type: "EPISODE" as const,
      resource_id: episode.id,
      status: "RESTORED" as const,
      error_code: null,
      message: "剧集已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
];
