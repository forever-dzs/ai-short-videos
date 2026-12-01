import type { ModelConfig, ProtocolConfig } from "@/interface/modelConfig";
import type { ModelType } from "@/interface/enums";

const trimSlash = (value: string) => value.replace(/\/+$/, "");

const joinUrl = (baseUrl: string, path: string) =>
  `${trimSlash(baseUrl)}${path.startsWith("/") ? path : `/${path}`}`;

const defaultBase = "https://api.example.com/v1";

const defaultStatusMapping = {
  queued: "QUEUED",
  pending: "QUEUED",
  submitted: "SUBMITTED",
  processing: "RUNNING",
  in_progress: "RUNNING",
  running: "RUNNING",
  completed: "SUCCEEDED",
  succeeded: "SUCCEEDED",
  success: "SUCCEEDED",
  failed: "FAILED",
  error: "FAILED",
  cancelled: "CANCELLED",
  canceled: "CANCELLED",
};

const llmProtocol = (baseUrl: string): ProtocolConfig => ({
  schema_version: "1.0",
  endpoint_url: joinUrl(baseUrl, "/chat/completions"),
  method: "POST",
  auth: { type: "BEARER" },
  headers: {},
  request_template: {
    model: "{{model_name}}",
    messages: "{{messages}}",
    temperature: 0.2,
    response_format: { type: "json_object" },
    max_completion_tokens: 8192,
  },
  response_mapping: {
    content_path: "choices.0.message.content",
    finish_reason_path: "choices.0.finish_reason",
    input_tokens_path: "usage.prompt_tokens",
    output_tokens_path: "usage.completion_tokens",
    request_id_path: "id",
    model_name_path: "model",
  },
});

const imageProtocol = (baseUrl: string): ProtocolConfig => ({
  schema_version: "1.0",
  endpoint_url: joinUrl(baseUrl, "/images/generations"),
  method: "POST",
  auth: { type: "BEARER" },
  headers: {},
  request_template: {
    model: "{{model_name}}",
    prompt: "{{prompt}}",
    n: 1,
    size: "1024x1024",
  },
  response_mapping: {
    image_url_path: "data.0.url",
    mime_type_path: "data.0.mime_type",
    request_id_path: "id",
  },
});

const videoProtocol = (baseUrl: string): ProtocolConfig => {
  return {
    schema_version: "1.0",
    endpoint_url: joinUrl(baseUrl, "/videos"),
    method: "POST",
    auth: { type: "BEARER" },
    headers: {},
    request_template: {
      model: "{{model_name}}",
      prompt: "{{prompt}}",
      duration: "{{duration_sec}}",
      aspect_ratio: "{{aspect_ratio}}",
      reference_media: "{{reference_media}}",
    },
    response_mapping: {
      error_message_path: "error.message",
    },
    media_mappings: [
      {
        source: "first_frame",
        target_path: "content",
        operation: "append",
        max_items: 1,
        item_template: {
          type: "image_url",
          image_url: { url: "{{url}}" },
          role: "first_frame",
        },
      },
      {
        source: "last_frame",
        target_path: "content",
        operation: "append",
        max_items: 1,
        item_template: {
          type: "image_url",
          image_url: { url: "{{url}}" },
          role: "last_frame",
        },
      },
      {
        source: "reference_images",
        target_path: "content",
        operation: "append_each",
        max_items: 9,
        item_template: {
          type: "image_url",
          image_url: { url: "{{url}}" },
          role: "reference_image",
        },
      },
    ],
    video: {
      query_url: joinUrl(baseUrl, "/videos/{{task_id}}"),
      query_method: "GET",
      task_id_path: "id",
      status_path: "status",
      result_url_path: "output.url",
      error_message_path: "error.message",
      status_mapping: defaultStatusMapping,
      supported_durations: [5, 10],
      max_reference_media: 9,
      download_with_auth: false,
    },
  };
};

export const buildDefaultProtocol = (
  modelType: ModelType,
  baseUrl = defaultBase,
): ProtocolConfig => {
  if (modelType === "LLM") return llmProtocol(baseUrl);
  if (modelType === "IMAGE") return imageProtocol(baseUrl);
  return videoProtocol(baseUrl);
};

export const protocolForConfig = (
  config: Pick<
    ModelConfig,
    "provider" | "base_url" | "protocol_config"
  > | null,
  modelType: ModelType,
): ProtocolConfig => {
  if (config?.protocol_config && Object.keys(config.protocol_config).length > 0) {
    return config.protocol_config;
  }
  return buildDefaultProtocol(modelType, config?.base_url || defaultBase);
};

export const parseProtocol = (value: string): ProtocolConfig => {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("协议配置必须是 JSON 对象");
  }
  return parsed as ProtocolConfig;
};
