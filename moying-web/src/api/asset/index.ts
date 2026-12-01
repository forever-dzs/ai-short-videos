import type { Page } from "@/interface/common";
import type {
  Asset,
  AssetCreatePayload,
  AssetImageUploadCreatePayload,
  AssetImageDeleteBatchResult,
  AssetImageDeleteItemResult,
  AssetImageUploadTicket,
  AssetListParams,
  AssetReference,
  AssetUpdatePayload,
  AssetVersion,
  CompleteAssetImageUploadPayload,
} from "@/interface/asset";
import type { GenerateAssetImagePayload } from "@/interface/shot";
import type { DeleteResult, RestoreResult } from "@/interface/common";
import type { JobAccepted } from "@/interface/job";
import {
  createIdempotencyKey,
  get,
  getBlob,
  post,
  request,
  type BlobDownloadResult,
  uploadToPresignedUrl,
} from "@/http";

export const getAssets = (params?: AssetListParams): Promise<Page<Asset>> =>
  get<Page<Asset>>("/assets", params as Record<string, unknown> | undefined);

export const getAsset = (id: string): Promise<Asset> =>
  get<Asset>(`/assets/${id}`);

export const getAssetVersions = (id: string): Promise<AssetVersion[]> =>
  get<Page<AssetVersion>>(`/assets/${id}/versions`, {
    page: 1,
    page_size: 100,
  }).then((page) => page.items);

export const getAssetReferences = (id: string): Promise<AssetReference[]> =>
  get<AssetReference[]>(`/assets/${id}/references`);

export const createAsset = (
  payload: AssetCreatePayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<Asset> =>
  post<Asset>("/assets", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const createAssetImageUpload = (
  payload: AssetImageUploadCreatePayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<AssetImageUploadTicket> =>
  post<AssetImageUploadTicket>("/assets/image-uploads", payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const completeAssetImageUpload = (
  assetId: string,
  payload: CompleteAssetImageUploadPayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<Asset> =>
  post<Asset>(`/assets/image-uploads/${assetId}/complete`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const uploadAssetImage = async (
  payload: AssetImageUploadCreatePayload,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<Asset> => {
  const ticket = await createAssetImageUpload(payload);
  await uploadToPresignedUrl(
    ticket.upload_url,
    file,
    ticket.upload_headers,
    onProgress,
  );
  return completeAssetImageUpload(ticket.asset_id, {
    media_object_id: ticket.media_object_id,
    size_bytes: file.size,
    content_type: payload.content_type,
  });
};

export const updateAsset = (
  id: string,
  payload: AssetUpdatePayload,
): Promise<Asset> =>
  request<Asset>({ method: "PUT", url: `/assets/${id}`, data: payload });

export const deleteAsset = (
  id: string,
  confirmPreserveReferences = false,
): Promise<DeleteResult> =>
  request<DeleteResult>({
    method: "DELETE",
    url: `/assets/${id}`,
    params: { confirm_preserve_references: confirmPreserveReferences },
  });

export const deleteAssetImage = (
  id: string,
): Promise<AssetImageDeleteItemResult> =>
  request<AssetImageDeleteItemResult>({
    method: "DELETE",
    url: `/assets/${id}/image`,
  });

export const batchDeleteAssetImages = (
  assetIds: string[],
  idempotencyKey = createIdempotencyKey(),
): Promise<AssetImageDeleteBatchResult> =>
  post<AssetImageDeleteBatchResult>(
    "/assets/batch-delete-images",
    { asset_ids: assetIds },
    { headers: { "Idempotency-Key": idempotencyKey } },
  );

export const confirmDeleteAsset = (
  id: string,
  confirmPreserveReferences: boolean,
  idempotencyKey = createIdempotencyKey(),
): Promise<DeleteResult> =>
  request<DeleteResult>({
    method: "DELETE",
    url: `/assets/${id}`,
    params: { confirm_preserve_references: confirmPreserveReferences },
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const restoreAsset = (
  id: string,
  idempotencyKey = createIdempotencyKey(),
): Promise<RestoreResult> =>
  post<RestoreResult>(`/assets/${id}/restore`, undefined, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const generateAssetImage = (
  id: string,
  payload: GenerateAssetImagePayload,
  idempotencyKey = createIdempotencyKey(),
): Promise<JobAccepted> =>
  post<JobAccepted>(`/assets/${id}/generate-image`, payload, {
    headers: { "Idempotency-Key": idempotencyKey },
  });

export const exportAssets = (
  params: AssetListParams,
): Promise<BlobDownloadResult> =>
  getBlob("/assets/export", params as Record<string, unknown>);
