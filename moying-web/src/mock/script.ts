import { http } from "msw";
import type {
  Script,
  GenerateScriptPayload,
  SaveScriptPayload,
  SplitEpisodesPayload,
} from "@/interface/script";
import type { Job, JobAccepted } from "@/interface/job";
import { db } from "@/mock/data/db";
import { addMockJob } from "@/mock/data/runtime";
import {
  delay,
  fail,
  idempotencyGuard,
  jsonBody,
  newId,
  ok,
  rememberIdempotency,
} from "@/mock/utils";

const deletedScripts = new Map<string, Script>();

const generatedJob = (
  projectId: string,
  jobType: string,
  inputSummary: Record<string, unknown>,
): Job => ({
  id: newId("job"),
  project_id: projectId,
  job_type: jobType,
  status: "RUNNING" as const,
  progress: 4,
  stage: "已接收任务",
  waiting_reason: null,
  attempt_no: 1,
  max_attempts: 3,
  parent_job_id: null,
  retryable: false,
  has_retry_child: false,
  retry_child_job_id: null,
  input_summary: inputSummary,
  error_code: null,
  error_message: null,
  created_at: new Date().toISOString(),
  started_at: new Date().toISOString(),
  finished_at: null,
});

const accepted = (job: Job): JobAccepted => ({
  job_id: job.id,
  status: job.status,
  accepted_at: job.created_at,
});

export const scriptHandlers = [
  http.get("/api/v1/projects/:projectId/scripts", async ({ params }) => {
    await delay(240);
    const items = db.scripts.filter((item) => item.project_id === params.projectId);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
  http.post("/api/v1/projects/:projectId/scripts/generate", async ({ params, request }) => {
    await delay(480);
    const payload = await jsonBody<GenerateScriptPayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const project = db.projects.find((item) => item.id === params.projectId);
    const novel = db.novels.find((item) => item.id === payload.novel_id);
    if (!project || !novel) return fail("RESOURCE_NOT_FOUND", "项目或小说不存在", 404);
    if (novel.parse_status !== "PARSED") {
      return fail("VALIDATION_ERROR", "小说尚未解析完成", 422);
    }
    const script: Script = {
      id: newId("script"),
      project_id: project.id,
      source_novel_id: novel.id,
      title: `${project.name} · 剧本`,
      content_markdown: `# ${project.name}\n\n剧本正在生成中。`,
      content_json: {},
      version: 1,
      episode_count: payload.episode_count,
      content_hash: "mock-generating-script",
      status: "GENERATING" as const,
      prompt_key: "script.writer",
      prompt_version: "1.0.0",
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    db.scripts.unshift(script);
    project.status = "ACTIVE";
    const job = generatedJob(
      project.id,
      "GENERATE_SCRIPT",
      { ...payload, script_id: script.id },
    );
    job.progress = 30;
    addMockJob(job);
    const result = accepted(job);
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.get("/api/v1/scripts/:id", async ({ params }) => {
    await delay(210);
    const script = db.scripts.find((item) => item.id === params.id);
    return script
      ? ok(script)
      : fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
  }),
  http.put("/api/v1/scripts/:id", async ({ params, request }) => {
    await delay(380);
    const script = db.scripts.find((item) => item.id === params.id);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    const payload = await jsonBody<SaveScriptPayload>(request);
    if (window.localStorage.getItem("moying:force-version-conflict") === "1") {
      window.localStorage.removeItem("moying:force-version-conflict");
      return fail(
        "VERSION_CONFLICT",
        "内容已在其他位置更新",
        409,
        {
          details: {
            current_version: script.version,
          },
        },
      );
    }
    if (payload.base_version !== script.version) {
      return fail(
        "VERSION_CONFLICT",
        "内容已在其他位置更新",
        409,
        { details: { current_version: script.version } },
      );
    }
    script.content_markdown = payload.content_markdown;
    script.version += 1;
    script.content_hash = `mock-script-hash-${script.id}-${script.version}`;
    script.updated_at = new Date().toISOString();
    const project = db.projects.find((item) => item.id === script.project_id);
    if (project) project.updated_at = script.updated_at;
    return ok(script);
  }),
  http.post("/api/v1/scripts/:id/split-episodes", async ({ params, request }) => {
    await delay(420);
    const payload = await jsonBody<SplitEpisodesPayload>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const script = db.scripts.find((item) => item.id === params.id);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    const job = generatedJob(
      script.project_id,
      "SPLIT_EPISODES",
      { script_id: script.id, ...payload },
    );
    addMockJob(job);
    const result = accepted(job);
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.delete("/api/v1/scripts/:id", async ({ params }) => {
    await delay(240);
    const script = db.scripts.find((item) => item.id === params.id);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    deletedScripts.set(script.id, script);
    db.scripts.splice(db.scripts.indexOf(script), 1);
    return new Response(null, { status: 204 });
  }),
  http.post("/api/v1/scripts/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const script = deletedScripts.get(params.id as string);
    if (!script) return fail("RESOURCE_NOT_FOUND", "剧本不存在", 404);
    deletedScripts.delete(script.id);
    db.scripts.unshift(script);
    const result = {
      resource_type: "SCRIPT" as const,
      resource_id: script.id,
      status: "RESTORED" as const,
      error_code: null,
      message: "剧本已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
];
