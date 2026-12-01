import { http } from "msw";
import type {
  ModelConfigCreatePayload,
  ModelConfigDraftTestPayload,
  ModelConfigUpdatePayload,
} from "@/interface/modelConfig";
import { db } from "@/mock/data/db";
import {
  delay,
  fail,
  jsonBody,
  newId,
  ok,
  paginate,
  readNumber,
} from "@/mock/utils";

export const modelConfigHandlers = [
  http.get("/api/v1/model-configs", async ({ request }) => {
    await delay(260);
    const url = new URL(request.url);
    const type = url.searchParams.get("model_type");
    const includeInternal = url.searchParams.get("include_internal") !== "false";
    const page = readNumber(url.searchParams.get("page"), 1);
    const pageSize = readNumber(url.searchParams.get("page_size"), 20);
    const rows = db.model_configs.filter(
      (item) =>
        (!type || item.model_type === type) &&
        (includeInternal || item.provider !== "mock"),
    );
    return ok(paginate(rows, page, pageSize));
  }),
  http.post("/api/v1/model-configs", async ({ request }) => {
    await delay(360);
    const payload = await jsonBody<ModelConfigCreatePayload>(request);
    if (!payload.api_key.trim()) {
      return fail("VALIDATION_ERROR", "API Key 不能为空", 422);
    }
    if (payload.is_default) {
      return fail(
        "MODEL_CONFIG_INVALID",
        "新配置需要先保存并测试成功后才能设为默认",
        422,
      );
    }
    const config = {
      id: newId("model"),
      provider: payload.provider,
      model_type: payload.model_type,
      model_name: payload.model_name,
      base_url: payload.base_url,
      protocol_config: payload.protocol_config ?? null,
      api_key_masked: `${payload.api_key.slice(0, 3)}-••••••••${payload.api_key.slice(-3)}`,
      enabled: false,
      is_default: false,
      last_test_status: null,
      last_tested_at: null,
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    db.model_configs.push(config);
    return ok(config);
  }),
  http.post("/api/v1/model-configs/test-and-create", async ({ request }) => {
    await delay(500);
    const payload = await jsonBody<ModelConfigCreatePayload>(request);
    if (!payload.api_key.trim()) {
      return fail("VALIDATION_ERROR", "API Key 不能为空", 422);
    }
    if (["invalid", "fail"].includes(payload.model_name.trim().toLowerCase())) {
      return fail("MODEL_CONFIG_INVALID", "连接测试失败，配置未保存", 422);
    }
    const config = {
      id: newId("model"),
      provider: payload.provider,
      model_type: payload.model_type,
      model_name: payload.model_name,
      base_url: payload.base_url,
      protocol_config: payload.protocol_config ?? null,
      api_key_masked: `${payload.api_key.slice(0, 3)}-••••••••${payload.api_key.slice(-3)}`,
      enabled: payload.enabled,
      is_default: payload.enabled,
      last_test_status: "SUCCEEDED" as const,
      last_tested_at: new Date().toISOString(),
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    };
    if (payload.enabled) {
      db.model_configs.forEach((item) => {
        if (item.model_type === config.model_type) {
          item.enabled = false;
          item.is_default = false;
        }
      });
    }
    db.model_configs.push(config);
    return ok(config);
  }),
  http.put("/api/v1/model-configs/:id", async ({ params, request }) => {
    await delay(320);
    const config = db.model_configs.find((item) => item.id === params.id);
    if (!config) return fail("RESOURCE_NOT_FOUND", "模型配置不存在", 404);
    const payload = await jsonBody<ModelConfigUpdatePayload>(request);
    const connectionChanged =
      Boolean(payload.api_key?.trim()) ||
      (payload.provider !== undefined && payload.provider !== config.provider) ||
      (payload.model_type !== undefined && payload.model_type !== config.model_type) ||
      (payload.model_name !== undefined && payload.model_name !== config.model_name) ||
      (payload.base_url !== undefined && payload.base_url !== config.base_url) ||
      (payload.protocol_config !== undefined &&
        JSON.stringify(payload.protocol_config) !==
          JSON.stringify(config.protocol_config));
    if (payload.is_default && payload.enabled === false) {
      return fail("MODEL_CONFIG_INVALID", "默认模型必须保持启用", 422);
    }
    if (payload.is_default && connectionChanged) {
      return fail(
        "MODEL_CONFIG_INVALID",
        "连接参数已变更，重新测试成功后才能设为默认",
        422,
      );
    }
    if (payload.is_default && config.last_test_status !== "SUCCEEDED") {
      return fail(
        "MODEL_CONFIG_INVALID",
        "模型配置需测试成功后才能设为默认",
        422,
      );
    }
    if (payload.is_default) {
      db.model_configs.forEach((item) => {
        if (item.model_type === config.model_type) item.is_default = false;
      });
    }
    if (payload.enabled && config.last_test_status !== "SUCCEEDED") {
      return fail("MODEL_CONFIG_INVALID", "模型配置需测试成功后才能启用", 422);
    }
    if (payload.enabled) {
      db.model_configs.forEach((item) => {
        if (item.model_type === config.model_type && item.id !== config.id) {
          item.enabled = false;
          item.is_default = false;
        }
      });
    }
    config.provider = payload.provider ?? config.provider;
    config.model_name = payload.model_name ?? config.model_name;
    config.base_url =
      payload.base_url !== undefined ? payload.base_url : config.base_url;
    config.protocol_config =
      payload.protocol_config !== undefined
        ? payload.protocol_config
        : config.protocol_config;
    config.enabled = connectionChanged
      ? false
      : (payload.enabled ?? config.enabled);
    config.is_default =
      connectionChanged && payload.is_default !== true
        ? false
        : config.enabled;
    if (payload.api_key?.trim()) {
      config.api_key_masked = `${payload.api_key.slice(0, 3)}-••••••••${payload.api_key.slice(-3)}`;
    }
    if (connectionChanged) {
      config.last_test_status = null;
      config.last_tested_at = null;
    }
    config.updated_at = new Date().toISOString();
    return ok(config);
  }),
  http.put("/api/v1/model-configs/:id/test-and-update", async ({ params, request }) => {
    await delay(500);
    const config = db.model_configs.find((item) => item.id === params.id);
    if (!config) return fail("RESOURCE_NOT_FOUND", "模型配置不存在", 404);
    const payload = await jsonBody<ModelConfigUpdatePayload>(request);
    const nextName = payload.model_name ?? config.model_name;
    if (["invalid", "fail"].includes(nextName.trim().toLowerCase())) {
      return fail("MODEL_CONFIG_INVALID", "连接测试失败，原配置已保留", 422);
    }
    config.provider = payload.provider ?? config.provider;
    config.model_name = nextName;
    config.base_url =
      payload.base_url !== undefined ? payload.base_url : config.base_url;
    config.protocol_config =
      payload.protocol_config !== undefined
        ? payload.protocol_config
        : config.protocol_config;
    if (payload.api_key?.trim()) {
      config.api_key_masked = `${payload.api_key.slice(0, 3)}-••••••••${payload.api_key.slice(-3)}`;
    }
    config.last_test_status = "SUCCEEDED";
    config.last_tested_at = new Date().toISOString();
    if (payload.enabled !== undefined) {
      config.enabled = payload.enabled;
      config.is_default = payload.enabled;
    }
    if (config.enabled) {
      db.model_configs.forEach((item) => {
        if (item.model_type === config.model_type && item.id !== config.id) {
          item.enabled = false;
          item.is_default = false;
        }
      });
    }
    config.updated_at = new Date().toISOString();
    return ok(config);
  }),
  http.delete("/api/v1/model-configs/:id", async ({ params }) => {
    await delay(260);
    const index = db.model_configs.findIndex((item) => item.id === params.id);
    if (index < 0) return fail("RESOURCE_NOT_FOUND", "模型配置不存在", 404);
    const [removed] = db.model_configs.splice(index, 1);
    return ok({
      resource_type: "MODEL_CONFIG",
      resource_id: removed.id,
      status: "DELETED",
      parent_resource_id: null,
      cascade: false,
      pending_reason: null,
      error_code: null,
      message: "已删除",
      deletion_batch_id: null,
    });
  }),
  http.post("/api/v1/model-configs/test-draft", async ({ request }) => {
    await delay(700);
    const payload = await jsonBody<ModelConfigDraftTestPayload>(request);
    const existing = payload.model_config_id
      ? db.model_configs.find((item) => item.id === payload.model_config_id)
      : null;
    const success =
      Boolean(payload.api_key?.trim() || existing) &&
      !["invalid", "fail"].includes(payload.model_name.trim().toLowerCase());
    return ok({
      status: success ? "SUCCEEDED" : "FAILED",
      latency_ms: success ? 120 : null,
      provider: payload.provider,
      model_name: payload.model_name,
      error_code: success ? null : "MODEL_CONFIG_INVALID",
      message: success ? "连接成功" : "模型配置不可用",
      tested_at: new Date().toISOString(),
    });
  }),
  http.post("/api/v1/model-configs/:id/test", async ({ params }) => {
    await delay(900);
    const config = db.model_configs.find((item) => item.id === params.id);
    if (!config) return fail("RESOURCE_NOT_FOUND", "模型配置不存在", 404);
    const success =
      config.enabled &&
      !["invalid", "fail"].includes(config.model_name.trim().toLowerCase());
    config.last_test_status = success ? "SUCCEEDED" : "FAILED";
    config.last_tested_at = new Date().toISOString();
    return ok({
      status: success ? "SUCCEEDED" : "FAILED",
      latency_ms: success ? 128 + Math.floor(Math.random() * 180) : null,
      provider: config.provider,
      model_name: config.model_name,
      error_code: success ? null : "PROVIDER_MODEL_UNAVAILABLE",
      message: success ? "连接成功" : "模型不可用",
      tested_at: config.last_tested_at,
    });
  }),
];
