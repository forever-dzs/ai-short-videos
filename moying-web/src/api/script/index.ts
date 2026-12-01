import type {
  GenerateScriptPayload,
  SaveScriptPayload,
  Script,
  ScriptListParams,
  SplitEpisodesPayload,
} from "@/interface/script";
import type { JobAccepted } from "@/interface/job";
import type { DeleteResult, RestoreResult } from "@/interface/common";
import type { Page } from "@/interface/common";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getProjectScripts = (
  projectId: string,
  params?: ScriptListParams,
): Promise<Script[]> =>
  get<Page<Script>>(
    `/projects/${projectId}/scripts`,
    params as Record<string, unknown>,
  ).then((page) => page.items);

export const generateScript = (
  projectId: string,
  payload: GenerateScriptPayload,
  idempotencyKey = createIdempotencyKey(),
  signal?: AbortSignal,
): Promise<JobAccepted> =>
  post<JobAccepted>(`/projects/${projectId}/scripts/generate`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
    signal,
  });

export const getScript = (id: string): Promise<Script> =>
  get<Script>(`/scripts/${id}`);

export const saveScript = (
  id: string,
  payload: SaveScriptPayload,
): Promise<Script> =>
  request<Script>({ method: "PUT", url: `/scripts/${id}`, data: payload });

export const splitScriptEpisodes = (
  id: string,
  payload: SplitEpisodesPayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/scripts/${id}/split-episodes`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const deleteScript = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({ method: "DELETE", url: `/scripts/${id}` });

export const restoreScript = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/scripts/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });
