import type {
  CompleteNovelUploadRequest,
  CreateNovelUploadRequest,
  Novel,
  NovelUploadInit,
} from "@/interface/novel";
import type { JobAccepted } from "@/interface/job";
import type { Page } from "@/interface/common";
import {
  createIdempotencyKey,
  get,
  post,
  uploadToPresignedUrl,
} from "@/http";
import { getJob } from "@/api/job";

/**
 * 创建上传记录。具体初始化路径仍需最终 OpenAPI 确认。
 */
export const createNovelUpload = (
  projectId: string,
  payload: CreateNovelUploadRequest,
  idempotencyKey = createIdempotencyKey(),
): Promise<NovelUploadInit> =>
  post<NovelUploadInit>(
    `/projects/${projectId}/novels/upload`,
    payload,
    { headers: { "Idempotency-Key": idempotencyKey } },
  );

export const completeNovelUpload = (
  novelId: string,
  payload: CompleteNovelUploadRequest,
  idempotencyKey = createIdempotencyKey(),
): Promise<Novel> =>
  post<Novel>(`/novels/${novelId}/complete-upload`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

/**
 * 四步上传：初始化、MinIO 直传、complete-upload、等待独立 parse 调用。
 */
export const uploadNovel = async (
  projectId: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<Novel> => {
  const init = await createNovelUpload(projectId, {
    filename: file.name,
    content_type: file.type || "application/octet-stream",
    size_bytes: file.size,
  });
  await uploadToPresignedUrl(
    init.upload_url,
    file,
    init.upload_headers,
    onProgress,
  );
  return completeNovelUpload(init.novel_id, {
    size_bytes: file.size,
    content_type: file.type || "application/octet-stream",
  });
};

export const getNovels = (projectId: string): Promise<Novel[]> =>
  get<Page<Novel>>(`/projects/${projectId}/novels`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const getNovel = (id: string): Promise<Novel> =>
  get<Novel>(`/novels/${id}`);

export const parseNovel = (
  id: string,
  payload: Record<string, unknown> = {},
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/novels/${id}/parse`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const parseNovelAndWait = async (
  id: string,
  payload: Record<string, unknown> = {},
  onProgress?: (progress: number | null, stage: string | null) => void,
): Promise<Novel> => {
  const accepted = await parseNovel(id, payload);
  const deadline = Date.now() + 15 * 60 * 1000;
  while (Date.now() < deadline) {
    const job = await getJob(accepted.job_id);
    onProgress?.(job.progress, job.stage);
    if (job.status === "SUCCEEDED") return getNovel(id);
    if (["FAILED", "CANCELLED"].includes(job.status)) {
      throw new Error(job.error_message ?? "小说解析失败");
    }
    await new Promise((resolve) => window.setTimeout(resolve, 1500));
  }
  throw new Error("小说解析超时，请稍后在任务中心查看");
};
