import type {
  ModelConfig,
  ModelConfigCreatePayload,
  ModelConfigDraftTestPayload,
  ModelConfigListParams,
  ModelConfigTestResult,
  ModelConfigUpdatePayload,
} from "@/interface/modelConfig";
import type { DeleteResult, Page } from "@/interface/common";
import { get, post, request } from "@/http";

export const getModelConfigs = (
  params?: ModelConfigListParams,
): Promise<Page<ModelConfig>> =>
  get<Page<ModelConfig>>(
    "/model-configs",
    params as Record<string, unknown> | undefined,
  );

export const getModelConfig = (id: string): Promise<ModelConfig> =>
  get<ModelConfig>(`/model-configs/${id}`);

export const createModelConfig = (
  payload: ModelConfigCreatePayload,
): Promise<ModelConfig> => post<ModelConfig>("/model-configs", payload);

export const testAndCreateModelConfig = (
  payload: ModelConfigCreatePayload,
): Promise<ModelConfig> =>
  post<ModelConfig>("/model-configs/test-and-create", payload);

export const updateModelConfig = (
  id: string,
  payload: ModelConfigUpdatePayload,
): Promise<ModelConfig> =>
  request<ModelConfig>({ method: "PUT", url: `/model-configs/${id}`, data: payload });

export const testAndUpdateModelConfig = (
  id: string,
  payload: ModelConfigUpdatePayload,
): Promise<ModelConfig> =>
  request<ModelConfig>({
    method: "PUT",
    url: `/model-configs/${id}/test-and-update`,
    data: payload,
  });

export const deleteModelConfig = (id: string): Promise<DeleteResult> =>
  request<DeleteResult>({ method: "DELETE", url: `/model-configs/${id}` });

export const testModelConfig = (id: string): Promise<ModelConfigTestResult> =>
  post<ModelConfigTestResult>(`/model-configs/${id}/test`);

export const testModelConfigDraft = (
  payload: ModelConfigDraftTestPayload,
): Promise<ModelConfigTestResult> =>
  post<ModelConfigTestResult>("/model-configs/test-draft", payload);
