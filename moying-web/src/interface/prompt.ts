import type { ISODateString } from "@/interface/common";

export interface PromptTemplate {
  prompt_key: string;
  title: string;
  description: string;
  content: string;
  default_content: string;
  default_version: string;
  custom_version: number | null;
  is_customized: boolean;
  required_placeholders: string[];
  locked_rules: string[];
  updated_at: ISODateString | null;
}

export interface PromptTemplateUpdatePayload {
  content: string;
}
