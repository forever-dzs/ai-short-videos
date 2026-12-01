import type {
  LoginPayload,
  LoginResult,
  RegisterPayload,
  User,
} from "@/interface/auth";
import { get, post, request } from "@/http";

/** Login with phone number and password. */
export const login = (payload: LoginPayload): Promise<LoginResult> =>
  post<LoginResult>("/auth/login", payload, {
  skip_error_modal: true,
  withCredentials: true,
});

/** Register a new phone-number account. */
export const register = (payload: RegisterPayload): Promise<User> =>
  post<User>(
    "/auth/register",
    {
      phone: payload.phone,
      password: payload.password,
    },
    { skip_error_modal: true, withCredentials: true },
  );

/** Get the current logged-in user. */
export const getMe = (): Promise<User> =>
  get<User>("/auth/me", undefined, undefined);

/** Rotate the short-lived access token using the HttpOnly refresh cookie. */
export const refreshToken = (): Promise<LoginResult> =>
  post<LoginResult>("/auth/refresh", undefined, {
    skip_error_modal: true,
    withCredentials: true,
  });

/** Revoke the current refresh session and clear the refresh cookie. */
export const logout = (): Promise<void> =>
  request<void>({
  method: "POST",
  url: "/auth/logout",
  skip_error_modal: true,
  withCredentials: true,
});
