import { http, HttpResponse } from "msw";
import type {
  CompleteNovelUploadRequest,
  CreateNovelUploadRequest,
  Novel,
  NovelUploadInit,
} from "@/interface/novel";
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
import { addMockJob } from "@/mock/data/runtime";

const chapters = (count: number) =>
  Array.from({ length: Math.min(count, 12) }, (_, index) => ({
    id: `chapter-${index + 1}`,
    index: index + 1,
    title: ["雪落长安", "城南旧巷", "玉佩微光", "暗潮初起", "风雪归人", "灯下故人"][index % 6],
    word_count: 2400 + index * 170,
    locked: index > 8,
  }));

export const novelHandlers = [
  http.post("/api/v1/projects/:projectId/novels/upload", async ({ params, request }) => {
    await delay(360);
    const payload = await jsonBody<CreateNovelUploadRequest>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const project = db.projects.find((item) => item.id === params.projectId);
    if (!project) return fail("RESOURCE_NOT_FOUND", "项目不存在", 404);
    const novel: Novel = {
      id: newId("novel"),
      project_id: project.id,
      title: payload.filename.replace(/\.[^.]+$/, ""),
      filename: payload.filename,
      media_object_id: newId("media"),
      word_count: 0,
      chapter_count: 0,
      parse_status: "UPLOADED",
      chapters: [],
      parsed_metadata: {},
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    db.novels.unshift(novel);
    const result: NovelUploadInit = {
      novel_id: novel.id,
      media_object_id: novel.media_object_id,
      upload_url: `/mock-upload/novels/${novel.id}`,
      upload_method: "PUT",
      upload_headers: { "Content-Type": "application/octet-stream" },
      expires_at: new Date(Date.now() + 900_000).toISOString(),
    };
    rememberIdempotency(guard.key, guard.fingerprint, result, 202);
    return ok(result, 202);
  }),
  http.put("/mock-upload/novels/:id", async ({ params, request }) => {
    await delay(600);
    const novel = db.novels.find((item) => item.id === params.id);
    if (!novel) return new HttpResponse(null, { status: 404 });
    const buffer = await request.arrayBuffer();
    novel.word_count = Math.max(1200, Math.floor(buffer.byteLength / 3));
    novel.chapter_count = Math.max(1, Math.min(80, Math.floor(buffer.byteLength / 1800) || 12));
    novel.chapters = chapters(novel.chapter_count);
    return new HttpResponse(null, { status: 200 });
  }),
  http.post("/api/v1/novels/:id/complete-upload", async ({ params, request }) => {
    await delay(460);
    const payload = await jsonBody<CompleteNovelUploadRequest>(request);
    const guard = idempotencyGuard(request, payload);
    if (guard.replay) return guard.replay;
    const novel = db.novels.find((item) => item.id === params.id);
    if (!novel) return fail("RESOURCE_NOT_FOUND", "小说不存在", 404);
    if (novel.word_count === 0) {
      return fail("MEDIA_UPLOAD_INCOMPLETE", "对象存储中的文件尚未完成上传", 409);
    }
    novel.parse_status = "UPLOADED";
    const project = db.projects.find((item) => item.id === novel.project_id);
    if (project) {
      project.novel_name = novel.title;
    }
    rememberIdempotency(guard.key, guard.fingerprint, novel);
    return ok(novel);
  }),
  http.get("/api/v1/projects/:projectId/novels", async ({ params }) => {
    await delay(220);
    const items = db.novels.filter((item) => item.project_id === params.projectId);
    return ok({ items, total: items.length, page: 1, page_size: 100 });
  }),
  http.get("/api/v1/novels/:id", async ({ params }) => {
    await delay(180);
    const novel = db.novels.find((item) => item.id === params.id);
    return novel ? ok(novel) : fail("RESOURCE_NOT_FOUND", "小说不存在", 404);
  }),
  http.post("/api/v1/novels/:id/parse", async ({ params }) => {
    await delay(1000);
    const novel = db.novels.find((item) => item.id === params.id);
    if (!novel) return fail("RESOURCE_NOT_FOUND", "小说不存在", 404);
    novel.parse_status = "PARSED";
    novel.chapter_count = Math.max(novel.chapter_count, 12);
    novel.chapters = chapters(novel.chapter_count);
    const project = db.projects.find((item) => item.id === novel.project_id);
    if (project) project.novel_name = novel.title;
    const job = {
      id: newId("job"),
      project_id: novel.project_id,
      project_name: "mock",
      job_type: "PARSE_NOVEL",
      status: "SUCCEEDED" as const,
      progress: 100,
      stage: "完成",
      waiting_reason: null,
      attempt_no: 1,
      max_attempts: 3,
      parent_job_id: null,
      retryable: false,
      has_retry_child: false,
      retry_child_job_id: null,
      input_summary: { novel_id: novel.id },
      error_code: null,
      error_message: null,
      created_at: new Date().toISOString(),
      started_at: new Date().toISOString(),
      finished_at: new Date().toISOString(),
    };
    addMockJob(job);
    return ok(
      {
        job_id: job.id,
        status: "SUCCEEDED",
        accepted_at: job.created_at,
      },
      202,
    );
  }),
];
