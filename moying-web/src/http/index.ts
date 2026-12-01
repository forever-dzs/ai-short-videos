import axios, {
  type AxiosRequestConfig,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from "axios";
import type { LoginResult } from "@/interface/auth";
import type { ApiResponse } from "@/interface/common";
import {
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "@/http/token";
import { normalizeApiError } from "@/http/errorHandler";

const baseURL = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export const httpClient = axios.create({
  baseURL,
  timeout: 30000,
  headers: { Accept: "application/json" },
});

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

const AUTH_REFRESH_EXEMPT_PATHS = [
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/logout",
];

export const shouldRefreshAccessToken = (
  config: Pick<RetryableConfig, "url" | "_retry"> | undefined,
): boolean => {
  if (!config || config._retry) return false;
  const path = config.url?.split("?")[0] ?? "";
  return !AUTH_REFRESH_EXEMPT_PATHS.some((endpoint) => path.endsWith(endpoint));
};

let refreshPromise: Promise<string> | null = null;

const refreshAccessToken = async (): Promise<string> => {
  const response = await axios.post<ApiResponse<LoginResult>>(
    `${baseURL}/auth/refresh`,
    undefined,
    { withCredentials: true },
  );
  setAccessToken(
    response.data.data.access_token,
    response.data.data.expires_in,
    response.data.data.session_expires_in,
  );
  return response.data.data.access_token;
};

httpClient.interceptors.request.use((config) => {
  const token = getAccessToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

httpClient.interceptors.response.use(
  (response) => response,
  async (error: unknown) => {
    if (!axios.isAxiosError(error)) throw normalizeApiError(error);
    const config = error.config as RetryableConfig | undefined;
    if (
      error.response?.status === 401 &&
      config &&
      shouldRefreshAccessToken(config)
    ) {
      config._retry = true;
      try {
        refreshPromise ??= refreshAccessToken().finally(() => {
          refreshPromise = null;
        });
        await refreshPromise;
        return httpClient(config);
      } catch {
        clearAccessToken();
        window.dispatchEvent(new Event("moying:auth-expired"));
      }
    }
    throw normalizeApiError(error);
  },
);

export const request = async <T>(config: AxiosRequestConfig): Promise<T> => {
  const response = await httpClient.request<ApiResponse<T>>(config);
  if (response.status === 204 || response.status === 205) {
    return undefined as T;
  }
  return response.data.data;
};

export const get = async <T>(
  url: string,
  params?: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<T> => request<T>({ method: "GET", url, params, signal });

export const post = async <T>(
  url: string,
  data?: unknown,
  config?: AxiosRequestConfig,
): Promise<T> =>
  request<T>({
    ...config,
    method: "POST",
    url,
    data,
  });

/** 生成一次用户操作使用的幂等键。 */
export const createIdempotencyKey = (): string => {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `moying-${Date.now()}-${Math.random().toString(36).slice(2)}`;
};

/**
 * 直传 MinIO 预签名地址。
 * 不携带业务 Bearer Token，也不解析 JSON 信封。
 */
export const uploadToPresignedUrl = async (
  url: string,
  file: File,
  headers: Record<string, string>,
  onUploadProgress?: (percent: number) => void,
): Promise<void> => {
  await axios.put(url, file, {
    headers,
    transformRequest: [(value: File) => value],
    onUploadProgress: (event) => {
      if (!onUploadProgress || !event.total) return;
      onUploadProgress(Math.round((event.loaded / event.total) * 100));
    },
  });
};

export interface BlobDownloadResult {
  blob: Blob;
  content_disposition: string | null;
  content_type: string | null;
}

/** 下载 CSV 等文件流，不经过普通 JSON 信封解包。 */
export const getBlob = async (
  url: string,
  params?: Record<string, unknown>,
): Promise<BlobDownloadResult> => {
  const response: AxiosResponse<Blob> = await httpClient.get(url, {
    params,
    responseType: "blob",
  });
  return {
    blob: response.data,
    content_disposition: response.headers["content-disposition"] ?? null,
    content_type: response.headers["content-type"]
      ? String(response.headers["content-type"])
      : null,
  };
};
