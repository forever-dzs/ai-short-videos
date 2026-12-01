import type { ISODateString, UUID } from "@/interface/common";
import type { CostSource, ModelType } from "@/interface/enums";

export interface CurrencyCost {
  currency: string;
  amount: number;
  estimated_amount: number;
  provider_reported_amount: number;
}

export interface CostRecord {
  id: UUID;
  job_id: UUID | null;
  project_id: UUID | null;
  provider: string;
  model_name: string;
  model_type: ModelType;
  usage_type: string;
  input_tokens: number | null;
  output_tokens: number | null;
  image_count: number | null;
  video_seconds: number | null;
  currency: string;
  price_version: string | null;
  amount: number;
  source: CostSource;
  provider_task_id: string | null;
  created_at: ISODateString;
}

export interface CostSummary {
  range: "TODAY" | "LAST_7_DAYS" | "LAST_30_DAYS" | "CUSTOM";
  from: ISODateString;
  to: ISODateString;
  record_count: number;
  by_currency: CurrencyCost[];
  updated_at: ISODateString;
}
