import {
  LockOutlined,
  PhoneOutlined,
  UserAddOutlined,
} from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Tabs, Typography } from "antd";
import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { login, register } from "@/api/auth";
import { setAccessToken } from "@/http/token";
import { DEMO_PASSWORD, DEMO_PHONE } from "@/mock/data/db";
import { LoginBrandPanel } from "@/pages/login/components/LoginBrandPanel";
import type { LoginPayload, RegisterPayload } from "@/interface/auth";
import { validatePhone } from "@/utils/validate";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/login/login.css";

interface LoginFormValues {
  phone: string;
  password: string;
}

interface RegisterFormValues extends LoginFormValues {
  confirmPassword: string;
}

const LoginPage = () => {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const useMockAuth = import.meta.env.VITE_USE_MOCK === "true";
  const [activeTab, setActiveTab] = useState<"login" | "register">("login");
  const [loginForm] = Form.useForm<LoginFormValues>();
  const [registerForm] = Form.useForm<RegisterFormValues>();

  const loginMutation = useMutation({
    mutationFn: (payload: LoginPayload) => login(payload),
    onError: (error) => message.error(getErrorMessage(error)),
    onSuccess: (result) => {
      setAccessToken(
        result.access_token,
        result.expires_in,
        result.session_expires_in,
      );
      queryClient.removeQueries();
      queryClient.setQueryData(["me"], result.user);
      const state = location.state as { from?: string } | null;
      navigate(state?.from ?? "/projects", { replace: true });
    },
  });

  const registerMutation = useMutation({
    mutationFn: (payload: RegisterPayload) => register(payload),
    onError: (error) => message.error(getErrorMessage(error)),
    onSuccess: (_user, payload) => {
      message.success("注册成功，正在登录");
      loginMutation.mutate({ phone: payload.phone, password: payload.password });
    },
  });

  const handleLogin = (values: LoginFormValues) => {
    loginMutation.mutate(values);
  };

  const handleRegister = (values: RegisterFormValues) => {
    if (values.password !== values.confirmPassword) {
      registerForm.setFields([
        {
          name: "confirmPassword",
          errors: ["两次输入的密码不一致"],
        },
      ]);
      return;
    }
    registerMutation.mutate({
      phone: values.phone,
      password: values.password,
      confirmPassword: values.confirmPassword,
    });
  };

  return (
    <main className="login-page">
      <LoginBrandPanel />
      <section className="login-form-panel">
        <div className="login-card">
          <div className="login-card-heading">
            <Typography.Title level={2}>登录工作台</Typography.Title>
            <Typography.Paragraph>
              使用手机号和密码继续创作。
            </Typography.Paragraph>
          </div>
          <Tabs
            activeKey={activeTab}
            onChange={(key) => setActiveTab(key as "login" | "register")}
            items={[
              {
                key: "login",
                label: "登录",
                children: (
                  <Form
                    form={loginForm}
                    layout="vertical"
                    initialValues={
                      useMockAuth
                        ? { phone: DEMO_PHONE, password: DEMO_PASSWORD }
                        : { phone: "", password: "" }
                    }
                    onFinish={handleLogin}
                  >
                    <Form.Item
                      label="手机号"
                      name="phone"
                      rules={[
                        { required: true, message: "请输入手机号" },
                        {
                          validator: (_, value: string) => {
                            const result = validatePhone(value ?? "");
                            return result.valid
                              ? Promise.resolve()
                              : Promise.reject(new Error(result.message));
                          },
                        },
                      ]}
                    >
                      <Input
                        size="large"
                        prefix={<PhoneOutlined />}
                        placeholder="请输入手机号"
                        autoComplete="tel"
                      />
                    </Form.Item>
                    <Form.Item
                      label="密码"
                      name="password"
                      rules={[{ required: true, message: "请输入密码" }]}
                    >
                      <Input.Password
                        size="large"
                        prefix={<LockOutlined />}
                        placeholder="请输入密码"
                        autoComplete="current-password"
                      />
                    </Form.Item>
                    <Button
                      type="primary"
                      size="large"
                      block
                      htmlType="submit"
                      loading={loginMutation.isPending}
                      className="login-submit"
                    >
                      登录
                    </Button>
                  </Form>
                ),
              },
              {
                key: "register",
                label: "注册",
                children: (
                  <Form
                    form={registerForm}
                    layout="vertical"
                    initialValues={{ phone: "", password: "", confirmPassword: "" }}
                    onFinish={handleRegister}
                  >
                    <Form.Item
                      label="手机号"
                      name="phone"
                      rules={[
                        { required: true, message: "请输入手机号" },
                        {
                          validator: (_, value: string) => {
                            const result = validatePhone(value ?? "");
                            return result.valid
                              ? Promise.resolve()
                              : Promise.reject(new Error(result.message));
                          },
                        },
                      ]}
                    >
                      <Input
                        size="large"
                        prefix={<PhoneOutlined />}
                        placeholder="请输入手机号"
                        autoComplete="tel"
                      />
                    </Form.Item>
                    <Form.Item
                      label="密码"
                      name="password"
                      rules={[
                        { required: true, message: "请输入密码" },
                        { min: 8, message: "密码至少 8 位" },
                      ]}
                    >
                      <Input.Password
                        size="large"
                        prefix={<LockOutlined />}
                        placeholder="设置登录密码"
                        autoComplete="new-password"
                      />
                    </Form.Item>
                    <Form.Item
                      label="确认密码"
                      name="confirmPassword"
                      rules={[{ required: true, message: "请再次输入密码" }]}
                    >
                      <Input.Password
                        size="large"
                        prefix={<LockOutlined />}
                        placeholder="再次输入密码"
                        autoComplete="new-password"
                      />
                    </Form.Item>
                    <Button
                      type="primary"
                      size="large"
                      block
                      htmlType="submit"
                      loading={registerMutation.isPending}
                      className="login-submit"
                    >
                      <UserAddOutlined /> 注册并登录
                    </Button>
                  </Form>
                ),
              },
            ]}
          />
          {useMockAuth && activeTab === "login" && (
            <div className="login-demo-tip">
              <span>演示账号已预填</span>
              <code>{DEMO_PHONE}</code>
              <span>密码</span>
              <code>{DEMO_PASSWORD}</code>
            </div>
          )}
          <div className="login-footer-links">
            <span>手机号登录 / 注册</span>
            <span>登录有效期 1 天</span>
          </div>
        </div>
      </section>
    </main>
  );
};

export default LoginPage;
