let accessToken: string | null = null;
let sessionExpiresAt: number | null = null;

export const setAccessToken = (
  token: string | null,
  expiresInSeconds?: number,
  sessionExpiresInSeconds?: number,
): void => {
  accessToken = token;
  sessionExpiresAt =
    token && sessionExpiresInSeconds
      ? Date.now() + sessionExpiresInSeconds * 1_000
      : token && expiresInSeconds
        ? Date.now() + expiresInSeconds * 1_000
        : null;
};

export const getAccessToken = (): string | null => accessToken;

export const getSessionExpiresAt = (): number | null => sessionExpiresAt;

export const clearAccessToken = (): void => {
  accessToken = null;
  sessionExpiresAt = null;
};
