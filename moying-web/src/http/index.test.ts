import { describe, expect, it } from "vitest";
import { shouldRefreshAccessToken } from "@/http";

describe("shouldRefreshAccessToken", () => {
  it("refreshes protected requests after an expired access token", () => {
    expect(shouldRefreshAccessToken({ url: "/projects" })).toBe(true);
    expect(shouldRefreshAccessToken({ url: "/auth/me" })).toBe(true);
  });

  it("does not refresh after auth credential or session mutations", () => {
    expect(shouldRefreshAccessToken({ url: "/auth/login" })).toBe(false);
    expect(shouldRefreshAccessToken({ url: "/auth/register" })).toBe(false);
    expect(shouldRefreshAccessToken({ url: "/auth/refresh" })).toBe(false);
    expect(shouldRefreshAccessToken({ url: "/auth/logout" })).toBe(false);
  });

  it("does not retry a request that has already been refreshed once", () => {
    expect(
      shouldRefreshAccessToken({ url: "/projects", _retry: true }),
    ).toBe(false);
  });
});
