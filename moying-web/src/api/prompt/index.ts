import type {
  PromptTemplate,
  PromptTemplateUpdatePayload,
} from "@/interface/prompt";
import { get, request } from "@/http";

export const getPromptTemplates = (): Promise<PromptTemplate[]> =>
  get<PromptTemplate[]>("/prompts");

export const updatePromptTemplate = (
  promptKey: string,
  payload: PromptTemplateUpdatePayload,
): Promise<PromptTemplate> =>
  request<PromptTemplate>({
    method: "PUT",
    url: `/prompts/${promptKey}`,
    data: payload,
  });

export const restorePromptTemplate = (
  promptKey: string,
): Promise<PromptTemplate> =>
  request<PromptTemplate>({
    method: "DELETE",
    url: `/prompts/${promptKey}`,
  });
