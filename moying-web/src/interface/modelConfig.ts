import type { ISODateString, UUID } from "@/interface/common";
import type { ModelTestStatus, ModelType } from "@/interface/enums";

export type ProtocolConfig = Record<string, unknown>;

export interface ModelConfig {
  id: UUID;
  provider: string;
  model_type: ModelType;
  model_name: string;
  base_url: string | null;
  protocol_config?: ProtocolConfig | null;
  api_key_masked: string;
  enabled: boolean;
  is_default: boolean;
  last_test_status: ModelTestStatus | null;
  last_tested_at: ISODateString | null;
  supported_video_durations?: number[] | null;
  max_video_duration_sec?: number | null;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface ModelConfigListParams {
  model_type?: ModelType;
  include_internal?: boolean;
  page?: number;
  page_size?: number;
}

export interface ModelConfigCreatePayload {
  provider: string;
  model_type: ModelType;
  model_name: string;
  base_url: string | null;
  protocol_config?: ProtocolConfig | null;
  api_key: string;
  enabled: boolean;
  is_default: boolean;
}

export interface ModelConfigUpdatePayload {
  provider?: string;
  model_type?: ModelType;
  model_name?: string;
  base_url?: string | null;
  protocol_config?: ProtocolConfig | null;
  api_key?: string;
  enabled?: boolean;
  is_default?: boolean;
}

export interface ModelConfigDraftTestPayload {
  model_config_id: UUID | null;
  provider: string;
  model_type: ModelType;
  model_name: string;
  base_url: string;
  api_key: string | null;
  protocol_config?: ProtocolConfig | null;
}

export interface ModelConfigTestResult {
  status: "SUCCEEDED" | "FAILED";
  latency_ms: number | null;
  provider: string;
  model_name: string;
  error_code: string | null;
  message: string | null;
  tested_at: ISODateString;
}

