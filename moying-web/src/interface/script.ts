import type { ISODateString, UUID } from "@/interface/common";
import type { ScriptStatus } from "@/interface/enums";

export interface Script {
  id: UUID;
  project_id: UUID;
  source_novel_id: UUID | null;
  title: string;
  version: number;
  episode_count: number;
  content_markdown: string;
  content_json: unknown;
  content_hash: string;
  status: ScriptStatus;
  prompt_key: string | null;
  prompt_version: string | null;
  created_at: ISODateString;
  updated_at: ISODateString;
}

export interface ScriptListParams {
  page?: number;
  page_size?: number;
}

/** 【待后端确认】生成剧本请求字段取自页面业务参数。 */
export interface GenerateScriptPayload {
  novel_id: UUID;
  episode_count: number;
}

export interface SaveScriptPayload {
  content_markdown: string;
  base_version: number;
}

/** 【待后端确认】拆集参数字段。 */
export interface SplitEpisodesPayload {
  source_script_version: number;
  model_config_id?: string | null;
  reset_downstream?: boolean;
}

export interface ScriptVersion {
  id: UUID;
  script_id: UUID;
  version: number;
  content_markdown: string;
  content_json: unknown;
  content_hash: string;
  source_novel_id: UUID | null;
  source_novel_hash: string | null;
  prompt_key: string | null;
  prompt_version: string | null;
  created_at: ISODateString;
}

