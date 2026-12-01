import { afterEach, describe, expect, it, vi } from "vitest";
import {
  clearAccessToken,
  getAccessToken,
  getSessionExpiresAt,
  setAccessToken,
} from "@/http/token";

describe("access token session", () => {
  afterEach(() => {
    vi.useRealTimers();
    clearAccessToken();
  });

  it("keeps the token until the one-day session deadline", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
    setAccessToken("access-token", 1800, 86400);

    expect(getAccessToken()).toBe("access-token");
    expect(getSessionExpiresAt()).toBe(Date.now() + 86_400_000);
    vi.setSystemTime(new Date("2026-01-01T12:00:00Z"));
    expect(getAccessToken()).toBe("access-token");
  });

  it("clears token state explicitly", () => {
    setAccessToken("access-token", 1800, 86400);
    clearAccessToken();

    expect(getAccessToken()).toBeNull();
    expect(getSessionExpiresAt()).toBeNull();
  });
});
