import type { Page } from "@/interface/common";
import type {
  Episode,
  EpisodeDetail,
  EpisodeListParams,
  EpisodeVersion,
  SaveEpisodePayload,
  SplitShotsPayload,
} from "@/interface/episode";
import type { JobAccepted } from "@/interface/job";
import type { GenerateEpisodeVideoRequest } from "@/interface/video";
import type { DeleteResult, RestoreResult } from "@/interface/common";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getScriptEpisodes = (
  scriptId: string,
  params?: EpisodeListParams,
): Promise<Page<Episode>> =>
  get<Page<Episode>>(
    `/scripts/${scriptId}/episodes`,
    params as Record<string, unknown>,
  );

export const getEpisode = (id: string): Promise<EpisodeDetail> =>
  get<EpisodeDetail>(`/episodes/${id}`);

export const saveEpisode = (
  id: string,
  payload: SaveEpisodePayload,
): Promise<EpisodeDetail> =>
  request<EpisodeDetail>({ method: "PUT", url: `/episodes/${id}`, data: payload });

export const getEpisodeVersions = (id: string): Promise<EpisodeVersion[]> =>
  get<Page<EpisodeVersion>>(`/episodes/${id}/versions`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const splitEpisodeShots = (
  id: string,
  payload: SplitShotsPayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/episodes/${id}/split-shots`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

/**
 * 创建整集视频生成批次。
 * 【后端待补 Q-9】generation_strategy 枚举与播放地址策略未冻结。
 */
export const generateEpisodeVideo = (
  episodeId: string,
  payload: GenerateEpisodeVideoRequest,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/episodes/${episodeId}/generate-video`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const deleteEpisode = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({ method: "DELETE", url: `/episodes/${id}` });

export const restoreEpisode = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/episodes/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });
