import { HttpResponse, type JsonBodyType } from "msw";
import type { ApiResponse, Page } from "@/interface/common";
import type { ApiError } from "@/interface/error";

export const delay = (ms = 260): Promise<void> =>
  new Promise((resolve) => window.setTimeout(resolve, ms));

export const ok = <T extends JsonBodyType>(data: T, status = 200): Response =>
  HttpResponse.json<ApiResponse<T>>(
    { code: 200, message: "成功", data },
    { status },
  );

export const fail = (
  code: string,
  message: string,
  status = 400,
  extra?: Partial<ApiError>,
): Response =>
  HttpResponse.json(
    {
      code: status,
      message,
      data: {
        error_code: code,
        retryable: extra?.retryable ?? status >= 500,
        details: extra?.details,
        trace_id: extra?.trace_id,
      },
    },
    { status },
  );

export const paginate = <T>(
  items: T[],
  page = 1,
  pageSize = 20,
): Page<T> => {
  const start = Math.max(0, (page - 1) * pageSize);
  return {
    items: items.slice(start, start + pageSize),
    total: items.length,
    page,
    page_size: pageSize,
  };
};

export const readNumber = (value: string | null, fallback: number): number => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
};

export const jsonBody = async <T>(request: Request): Promise<T> =>
  (await request.json()) as T;

export const newId = (prefix: string): string =>
  `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

interface IdempotencyEntry {
  fingerprint: string;
  data: JsonBodyType;
  status: number;
}

const idempotencyStore = new Map<string, IdempotencyEntry>();

export interface IdempotencyGuardResult {
  key: string;
  fingerprint: string;
  replay: Response | null;
}

/**
 * 校验 Idempotency-Key；同键同体返回原响应，同键异体返回 409。
 */
export const idempotencyGuard = (
  request: Request,
  payload: unknown,
): IdempotencyGuardResult => {
  const key = request.headers.get("Idempotency-Key");
  if (!key) {
    return {
      key: "",
      fingerprint: "",
      replay: fail("IDEMPOTENCY_KEY_REQUIRED", "缺少 Idempotency-Key", 400),
    };
  }
  const fingerprint = `${request.method}:${request.url}:${JSON.stringify(payload)}`;
  const existing = idempotencyStore.get(key);
  if (!existing) return { key, fingerprint, replay: null };
  if (existing.fingerprint !== fingerprint) {
    return {
      key,
      fingerprint,
      replay: fail(
        "IDEMPOTENCY_KEY_REUSED",
        "同一幂等键不能用于不同请求",
        409,
      ),
    };
  }
  return {
    key,
    fingerprint,
    replay: ok(existing.data, existing.status),
  };
};

export const rememberIdempotency = (
  key: string,
  fingerprint: string,
  data: JsonBodyType,
  status = 200,
): void => {
  if (!key) return;
  idempotencyStore.set(key, { fingerprint, data, status });
};
