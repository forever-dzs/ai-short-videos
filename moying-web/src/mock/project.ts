import { http } from "msw";
import type {
  Project,
  ProjectCreatePayload,
  ProjectUpdatePayload,
} from "@/interface/project";
import { db } from "@/mock/data/db";
import {
  delay,
  fail,
  jsonBody,
  idempotencyGuard,
  newId,
  ok,
  paginate,
  readNumber,
  rememberIdempotency,
} from "@/mock/utils";

export const projectHandlers = [
  http.get("/api/v1/projects", async ({ request }) => {
    await delay(300);
    const url = new URL(request.url);
    const items = db.projects.filter((item) => !item.deleted_at);
    return ok(
      paginate(
        items,
        readNumber(url.searchParams.get("page"), 1),
        readNumber(url.searchParams.get("page_size"), 20),
      ),
    );
  }),
  http.get("/api/v1/projects/:id", async ({ params }) => {
    await delay(220);
    const project = db.projects.find((item) => item.id === params.id);
    return project ? ok(project) : fail("RESOURCE_NOT_FOUND", "项目不存在", 404);
  }),
  http.post("/api/v1/projects", async ({ request }) => {
    await delay(420);
    const payload = await jsonBody<ProjectCreatePayload>(request);
    const project: Project = {
      id: newId("project"),
      name: payload.name,
      description: payload.description,
      status: "ACTIVE",
      episode_total: 0,
      episode_completed: 0,
      storyboard_episode_completed: 0,
      shot_total: 0,
      video_shot_total: 0,
      video_shot_completed: 0,
      video_segment_total: 0,
      video_segment_completed: 0,
      episode_video_total: 0,
      asset_total: 0,
      progress: null,
      novel_name: null,
      cost_by_currency: [],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      deleted_at: null,
    };
    db.projects.unshift(project);
    return ok(project, 201);
  }),
  http.put("/api/v1/projects/:id", async ({ params, request }) => {
    await delay(260);
    const project = db.projects.find((item) => item.id === params.id);
    if (!project) return fail("RESOURCE_NOT_FOUND", "项目不存在", 404);
    const payload = await jsonBody<ProjectUpdatePayload>(request);
    if (payload.name !== undefined) project.name = payload.name;
    if (payload.description !== undefined) project.description = payload.description;
    project.updated_at = new Date().toISOString();
    return ok(project);
  }),
  http.delete("/api/v1/projects/:id", async ({ params }) => {
    await delay(280);
    const project = db.projects.find((item) => item.id === params.id);
    if (!project) return fail("RESOURCE_NOT_FOUND", "项目不存在", 404);
    if (
      db.jobs.some(
        (job) =>
          job.project_id === project.id &&
          [
            "PENDING",
            "QUEUED",
            "RUNNING",
            "WAITING_PROVIDER",
            "WAITING_REVIEW",
            "CANCELLING",
          ].includes(job.status),
      )
    ) {
      return fail("JOB_ACTIVE", "项目存在运行中的任务，请先取消并等待终止", 409);
    }
    project.deleted_at = new Date().toISOString();
    return new Response(null, { status: 204 });
  }),
  http.post("/api/v1/projects/:id/restore", async ({ params, request }) => {
    await delay(220);
    const guard = idempotencyGuard(request, { resource_id: params.id });
    if (guard.replay) return guard.replay;
    const project = db.projects.find((item) => item.id === params.id);
    if (!project) return fail("RESOURCE_NOT_FOUND", "项目不存在", 404);
    project.deleted_at = null;
    project.updated_at = new Date().toISOString();
    const result = {
      resource_type: "PROJECT" as const,
      resource_id: project.id,
      status: "RESTORED" as const,
      error_code: null,
      message: "项目已恢复",
    };
    rememberIdempotency(guard.key, guard.fingerprint, result);
    return ok(result);
  }),
];
