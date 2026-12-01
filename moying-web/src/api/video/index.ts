import type { Page } from "@/interface/common";
import type {
  ComposeEpisodeVideoRequest,
  DownloadTicket,
  EpisodeVideo,
  VideoGenerationBatch,
  VideoLibraryItem,
  VideoListParams,
  VideoSegment,
} from "@/interface/video";
import type { JobAccepted } from "@/interface/job";
import type { DeleteResult, RestoreResult } from "@/interface/common";
import { createIdempotencyKey, get, post, request } from "@/http";

export const getProjectVideos = (
  projectId: string,
  params?: VideoListParams,
): Promise<Page<VideoLibraryItem>> =>
  get<Page<VideoLibraryItem>>(
    `/projects/${projectId}/videos`,
    params as Record<string, unknown>,
  );

export const getVideoLibrary = (
  params?: VideoListParams & { project_id?: string },
): Promise<Page<VideoLibraryItem>> =>
  get<Page<VideoLibraryItem>>(
    "/video-library",
    params as Record<string, unknown> | undefined,
  );

export const getVideoSegment = (id: string): Promise<VideoSegment> =>
  get<VideoSegment>(`/video-segments/${id}`);

export const getEpisodeVideo = (id: string): Promise<EpisodeVideo> =>
  get<EpisodeVideo>(`/videos/${id}`);

export const getVideoDownloadUrl = (id: string): Promise<DownloadTicket> =>
  get<DownloadTicket>(`/videos/${id}/download`);

export const deleteVideo = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({ method: "DELETE", url: `/videos/${id}` });

export const deleteVideoSegment = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({
    method: "DELETE",
    url: `/video-segments/${id}`,
  });

export const getVideoBatch = (id: string): Promise<VideoGenerationBatch> =>
  get<VideoGenerationBatch>(`/video-batches/${id}`);

export const getVideoBatchSegments = (id: string): Promise<Page<VideoSegment>> =>
  get<Page<VideoSegment>>(`/video-batches/${id}/segments`);

export const composeVideoBatch = (
  id: string,
  payload: ComposeEpisodeVideoRequest,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/video-batches/${id}/compose`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const restoreVideoSegment = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/video-segments/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const restoreEpisodeVideo = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/videos/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });
