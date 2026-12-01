import { http, HttpResponse } from "msw";
import type {
  LoginPayload,
  LoginResult,
  RegisterPayload,
  User,
} from "@/interface/auth";
import { db, DEMO_PASSWORD, DEMO_PHONE } from "@/mock/data/db";
import { delay, fail, jsonBody, ok } from "@/mock/utils";

const sessionFlag = "moying_demo_session";
let registeredPassword = DEMO_PASSWORD;

const loginResult = (): LoginResult => ({
  access_token: `mock-access-${Date.now()}`,
  token_type: "Bearer",
  expires_in: 1800,
  session_expires_in: 86400,
  user: db.user,
});

export const authHandlers = [
  http.post("/api/v1/auth/login", async ({ request }) => {
    await delay(360);
    const payload = await jsonBody<LoginPayload>(request);
    if (
      payload.phone.trim() !== db.user.phone ||
      payload.password !== registeredPassword
    ) {
      return fail("INVALID_CREDENTIALS", "手机号或密码错误", 401);
    }
    window.localStorage.setItem(sessionFlag, "1");
    return ok(loginResult());
  }),
  http.post("/api/v1/auth/refresh", async () => {
    await delay(160);
    if (window.localStorage.getItem(sessionFlag) !== "1") {
      return fail("INVALID_REFRESH_TOKEN", "登录状态已过期", 401);
    }
    return ok(loginResult());
  }),
  http.get("/api/v1/auth/me", async ({ request }) => {
    await delay(120);
    if (!request.headers.get("Authorization")) {
      return fail("INVALID_ACCESS_TOKEN", "Access Token 缺失", 401);
    }
    return ok(db.user);
  }),
  http.post("/api/v1/auth/logout", async () => {
    await delay(120);
    window.localStorage.removeItem(sessionFlag);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post("/api/v1/auth/register", async ({ request }) => {
    await delay(300);
    const payload = await jsonBody<RegisterPayload>(request);
    if (payload.phone.trim() !== DEMO_PHONE) {
      db.user = {
        ...db.user,
        id: `user-${payload.phone}`,
        phone: payload.phone.trim(),
      };
    }
    registeredPassword = payload.password;
    return ok(db.user, 201);
  }),
];

export const mockRegisteredUser = (): User => db.user;
