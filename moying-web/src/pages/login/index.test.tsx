import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "antd";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { login, register } from "@/api/auth";
import type { LoginResult, User } from "@/interface/auth";
import LoginPage from "@/pages/login";

vi.mock("@/api/auth", () => ({
  login: vi.fn(),
  register: vi.fn(),
}));

const user = {
  id: "user-1",
  phone: "13912345678",
  status: "ACTIVE",
  created_at: "2026-01-01T00:00:00Z",
} as User;

const loginResult = {
  access_token: "access-token",
  token_type: "bearer",
  expires_in: 1800,
  session_expires_in: 86400,
  user,
} as LoginResult;

const renderPage = () => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  render(
    <QueryClientProvider client={queryClient}>
      <App>
        <MemoryRouter initialEntries={["/login"]}>
          <LoginPage />
        </MemoryRouter>
      </App>
    </QueryClientProvider>,
  );
};

describe("LoginPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: (query: string) => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      }),
    });
  });

  it("marks phone fields as required", () => {
    renderPage();

    const loginPanel = screen.getByRole("tabpanel", { name: "登录" });
    expect(
      within(loginPanel).getByText("手机号").closest("label"),
    ).toHaveClass("ant-form-item-required");

    fireEvent.click(screen.getByRole("tab", { name: "注册" }));
    const registerPanel = screen.getByRole("tabpanel", { name: "注册" });
    expect(
      within(registerPanel).getByText("手机号").closest("label"),
    ).toHaveClass("ant-form-item-required");
  });

  it("logs in with phone and password", async () => {
    vi.mocked(login).mockResolvedValue(loginResult);
    renderPage();

    const loginPanel = screen.getByRole("tabpanel", { name: "登录" });
    fireEvent.change(within(loginPanel).getByPlaceholderText("请输入手机号"), {
      target: { value: "13912345678" },
    });
    fireEvent.change(within(loginPanel).getByPlaceholderText("请输入密码"), {
      target: { value: "StrongPassword123" },
    });
    fireEvent.click(within(loginPanel).getByRole("button", { name: /登\s*录/ }));

    await waitFor(() => {
      expect(login).toHaveBeenCalledWith({
        phone: "13912345678",
        password: "StrongPassword123",
      });
    });
  });

  it("registers with phone and matching passwords, then logs in", async () => {
    vi.mocked(register).mockResolvedValue(user);
    vi.mocked(login).mockResolvedValue(loginResult);
    renderPage();

    fireEvent.click(screen.getByRole("tab", { name: "注册" }));
    const registerPanel = screen.getByRole("tabpanel", { name: "注册" });
    fireEvent.change(within(registerPanel).getByPlaceholderText("请输入手机号"), {
      target: { value: "13912345678" },
    });
    fireEvent.change(within(registerPanel).getByPlaceholderText("设置登录密码"), {
      target: { value: "StrongPassword123" },
    });
    fireEvent.change(within(registerPanel).getByPlaceholderText("再次输入密码"), {
      target: { value: "StrongPassword123" },
    });
    fireEvent.click(
      within(registerPanel).getByRole("button", { name: /注册并登录/ }),
    );

    await waitFor(() => {
      expect(register).toHaveBeenCalledWith({
        phone: "13912345678",
        password: "StrongPassword123",
        confirmPassword: "StrongPassword123",
      });
    });
    await waitFor(() => {
      expect(login).toHaveBeenCalledWith({
        phone: "13912345678",
        password: "StrongPassword123",
      });
    });
  });
});
