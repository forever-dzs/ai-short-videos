import type { Page } from "@/interface/common";
import type {
  BindShotAssetsPayload,
  Shot,
  ShotDetail,
  ShotListParams,
  UpdateShotPayload,
  UpdateShotPromptPayload,
} from "@/interface/shot";
import { get, request } from "@/http";

export const getEpisodeShots = (
  episodeId: string,
  params?: ShotListParams,
): Promise<Page<Shot>> =>
  get<Page<Shot>>(
    `/episodes/${episodeId}/shots`,
    params as Record<string, unknown>,
  );

export const getShot = (id: string): Promise<ShotDetail> =>
  get<ShotDetail>(`/shots/${id}`);

export const updateShot = (
  id: string,
  payload: UpdateShotPayload,
): Promise<ShotDetail> =>
  request<ShotDetail>({
    method: "PUT",
    url: `/shots/${id}`,
    data: payload,
  });

export const updateShotPrompt = (
  id: string,
  payload: UpdateShotPromptPayload,
): Promise<ShotDetail> =>
  request<ShotDetail>({
    method: "PUT",
    url: `/shots/${id}/prompt`,
    data: payload,
  });

export const bindShotAssets = (
  id: string,
  payload: BindShotAssetsPayload,
): Promise<ShotDetail> =>
  request<ShotDetail>({
    method: "POST",
    url: `/shots/${id}/assets`,
    data: payload,
  });
