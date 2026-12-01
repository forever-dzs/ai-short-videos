import {
  BellOutlined,
  DeleteOutlined,
  FileTextOutlined,
  LogoutOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  PictureOutlined,
  ProjectOutlined,
  ReadOutlined,
  SettingOutlined,
  ThunderboltOutlined,
  VideoCameraOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Avatar, Button, Layout, Menu, Space, Tooltip, Typography } from "antd";
import { useEffect, useMemo } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { getMe, logout } from "@/api/auth";
import { getPreferences } from "@/api/preference";
import { eventBus } from "@/events";
import { clearAccessToken } from "@/http/token";
import { useGlobalJobEvents } from "@/hooks/job/useGlobalJobEvents";
import { useAppStore } from "@/stores/appStore";
import { useSelectionStore } from "@/stores/selectionStore";

const { Sider, Content } = Layout;

const MENU_ITEMS = [
  { key: "/projects", icon: <ProjectOutlined />, label: "项目" },
  { key: "/assets", icon: <PictureOutlined />, label: "资产库" },
  { key: "/videos", icon: <VideoCameraOutlined />, label: "视频库" },
  { key: "/jobs", icon: <ThunderboltOutlined />, label: "任务中心" },
  { key: "/prompts", icon: <ReadOutlined />, label: "提示词" },
  { key: "/recycle-bin", icon: <DeleteOutlined />, label: "回收站" },
  { key: "/settings", icon: <SettingOutlined />, label: "设置" },
];

const getSelectedMenuKey = (pathname: string): string => {
  if (pathname.startsWith("/assets")) return "/assets";
  if (pathname.startsWith("/videos")) return "/videos";
  if (pathname.startsWith("/jobs")) return "/jobs";
  if (pathname.startsWith("/prompts")) return "/prompts";
  if (pathname.startsWith("/recycle-bin")) return "/recycle-bin";
  if (pathname.startsWith("/settings")) return "/settings";
  return "/projects";
};

const getBreadcrumbs = (pathname: string): string[] => {
  if (pathname === "/projects/new") return ["项目", "新建项目"];
  if (pathname.includes("/storyboard")) return ["项目", "分镜"];
  if (pathname.includes("/episodes/")) return ["项目", "单集编辑"];
  if (pathname.includes("/episodes")) return ["项目", "剧集"];
  if (pathname.includes("/scripts/")) return ["项目", "剧本"];
  if (pathname.startsWith("/projects")) return ["项目"];
  if (pathname.startsWith("/assets")) return ["资产库"];
  if (pathname.startsWith("/videos")) return ["视频库"];
  if (pathname.startsWith("/jobs")) return ["任务中心"];
  if (pathname.startsWith("/prompts")) return ["提示词管理"];
  if (pathname.startsWith("/recycle-bin")) return ["回收站"];
  return ["设置"];
};

export const AppLayout = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const collapsed = useAppStore((state) => state.sider_collapsed);
  const setCollapsed = useAppStore((state) => state.setSiderCollapsed);
  const sseState = useAppStore((state) => state.sse_state);
  const exitSelection = useSelectionStore((state) => state.exit);
  useGlobalJobEvents();
  const setGenerationPreferences = useAppStore(
    (state) => state.setGenerationPreferences,
  );

  const userQuery = useQuery({
    queryKey: ["me"],
    queryFn: getMe,
    staleTime: Number.POSITIVE_INFINITY,
  });

  const preferencesQuery = useQuery({
    queryKey: ["preferences"],
    queryFn: getPreferences,
    staleTime: 60_000,
  });

  useEffect(() => {
    const preferences = preferencesQuery.data;
    if (!preferences) return;
    setGenerationPreferences({
      ...useAppStore.getState().generation_preferences,
      aspect_ratio: preferences.default_aspect_ratio,
      episode_count: preferences.default_episode_count,
      target_duration_sec: preferences.default_episode_duration_sec,
      default_shot_duration_sec: preferences.default_shot_duration_sec,
      duration_strategy: preferences.default_duration_strategy,
      script_revision_limit: preferences.script_revision_limit,
      episode_split_revision_limit: preferences.episode_split_revision_limit,
      storyboard_revision_limit: preferences.storyboard_revision_limit,
      analysis_depth: preferences.analysis_depth,
      analysis_max_chunks: preferences.analysis_max_chunks,
      transient_retry_limit: preferences.transient_retry_limit,
      retry_backoff_seconds: preferences.retry_backoff_seconds,
      video_segment_strategy: preferences.video_segment_strategy,
      asset_image_profile: preferences.asset_image_profile,
    });
  }, [preferencesQuery.data, setGenerationPreferences]);

  useEffect(() => {
    exitSelection();
  }, [exitSelection, location.pathname]);

  const logoutMutation = useMutation({
    mutationFn: logout,
    onMutate: () => {
      eventBus.stop();
      clearAccessToken();
      navigate("/login", { replace: true });
      void queryClient.cancelQueries();
    },
  });

  const breadcrumbs = useMemo(
    () => getBreadcrumbs(location.pathname),
    [location.pathname],
  );
  return (
    <Layout className="app-shell">
      <Sider
        width={232}
        collapsedWidth={72}
        collapsed={collapsed}
        className="app-sider"
        theme="light"
      >
        <div className="brand">
          <div className="brand-mark">墨</div>
          {!collapsed && (
            <div>
              <div className="brand-name">墨影 AI</div>
              <div className="brand-sub">小说转短视频工作台</div>
            </div>
          )}
        </div>
        <Menu
          mode="inline"
          selectedKeys={[getSelectedMenuKey(location.pathname)]}
          items={MENU_ITEMS}
          className="app-menu"
          onClick={({ key }) => {
            if (location.pathname !== key) navigate(key);
          }}
        />
        <div className="sider-foot">
          <Avatar size={30} className="user-avatar">
            墨
          </Avatar>
          {!collapsed && (
            <div className="user-meta">
              <div className="user-name">
                {userQuery.data?.phone ?? "已登录用户"}
              </div>
              <div className="user-role">创作工作区</div>
            </div>
          )}
          {!collapsed && (
            <Tooltip title="退出登录">
              <Button
                type="text"
                icon={<LogoutOutlined />}
                loading={logoutMutation.isPending}
                onClick={() => logoutMutation.mutate()}
                aria-label="退出登录"
              />
            </Tooltip>
          )}
        </div>
      </Sider>
      <Layout>
        <header className="topbar">
          <Tooltip title={collapsed ? "展开侧栏" : "收起侧栏"}>
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed(!collapsed)}
              aria-label={collapsed ? "展开侧栏" : "收起侧栏"}
            />
          </Tooltip>
          <div className="crumbs">
            {breadcrumbs.map((crumb, index) => (
              <span key={`${crumb}-${index}`}>
                {index > 0 && <span className="crumb-sep">/</span>}
                <span className={index === breadcrumbs.length - 1 ? "crumb-current" : ""}>
                  {crumb}
                </span>
              </span>
            ))}
          </div>
          <div className="topbar-right">
            <Tooltip title="任务通知">
              <Button type="text" icon={<BellOutlined />} aria-label="任务通知" />
            </Tooltip>
            <Link to="/jobs" className="topbar-link">
              <FileTextOutlined /> 任务
            </Link>
          </div>
        </header>
        {sseState === "fallback" && (
          <Alert
            className="connection-alert"
            type="warning"
            showIcon
            banner
            message="实时连接不可用，正在使用 5 秒轮询同步任务状态"
          />
        )}
        <Content className="app-content">
          {preferencesQuery.isLoading ? null : <Outlet />}
        </Content>
      </Layout>
    </Layout>
  );
};

export const AppBrand = () => (
  <Space align="center" size={12}>
    <span className="brand-mark">墨</span>
    <span>
      <Typography.Title level={4} className="brand-inline">
        墨影 AI
      </Typography.Title>
      <Typography.Text className="brand-inline-sub">
        小说转短视频工作台
      </Typography.Text>
    </span>
  </Space>
);
