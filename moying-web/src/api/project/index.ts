import type { DeleteResult, Page, RestoreResult } from "@/interface/common";
import type {
  Project,
  ProjectCreatePayload,
  ProjectListParams,
  ProjectUpdatePayload,
} from "@/interface/project";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getProjects = (params?: ProjectListParams): Promise<Page<Project>> =>
  get<Page<Project>>("/projects", params as Record<string, unknown> | undefined);

export const getProject = (id: string): Promise<Project> =>
  get<Project>(`/projects/${id}`);

export const createProject = (payload: ProjectCreatePayload): Promise<Project> =>
  post<Project>("/projects", payload, {
    headers: { "Idempotency-Key": createIdempotencyKey() },
  });

export const updateProject = (
  id: string,
  payload: ProjectUpdatePayload,
): Promise<Project> =>
  request<Project>({ method: "PUT", url: `/projects/${id}`, data: payload });

export const deleteProject = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({ method: "DELETE", url: `/projects/${id}` });

export const restoreProject = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/projects/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

