import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Result, Spin } from "antd";
import { lazy, Suspense, useEffect } from "react";
import {
  createBrowserRouter,
  Navigate,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { getMe } from "@/api/auth";
import {
  clearAccessToken,
  getSessionExpiresAt,
} from "@/http/token";
import { AppLayout } from "@/components/layout";

const LoginPage = lazy(() => import("@/pages/login"));
const ProjectPage = lazy(() => import("@/pages/project"));
const ProjectCreatePage = lazy(() => import("@/pages/projectCreate"));
const ScriptPage = lazy(() => import("@/pages/script"));
const EpisodePage = lazy(() => import("@/pages/episode"));
const EpisodeDetailPage = lazy(() => import("@/pages/episodeDetail"));
const StoryboardPage = lazy(() => import("@/pages/storyboard"));
const AssetPage = lazy(() => import("@/pages/asset"));
const VideoPage = lazy(() => import("@/pages/video"));
const JobPage = lazy(() => import("@/pages/job"));
const PromptManagePage = lazy(() => import("@/pages/prompt"));
const RecycleBinPage = lazy(() => import("@/pages/recycleBin"));
const SettingPage = lazy(() => import("@/pages/setting"));

const LoadingScreen = () => (
  <div className="boot-screen">
    <Spin size="large" />
    <span>正在加载工作台</span>
  </div>
);

const PageSuspense = ({ children }: { children: React.ReactNode }) => (
  <Suspense fallback={<LoadingScreen />}>{children}</Suspense>
);

const ProtectedRoute = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: getMe,
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
  });

  useEffect(() => {
    const redirectToLogin = () => {
      clearAccessToken();
      queryClient.removeQueries({ queryKey: ["me"] });
      navigate("/login", {
        replace: true,
        state: { from: `${location.pathname}${location.search}` },
      });
    };
    const onExpired = () => redirectToLogin();
    window.addEventListener("moying:auth-expired", onExpired);

    const expiresAt = getSessionExpiresAt();
    const expiryTimer =
      expiresAt === null
        ? undefined
        : window.setTimeout(
            () => window.dispatchEvent(new Event("moying:auth-expired")),
            Math.max(0, expiresAt - Date.now()),
          );

    return () => {
      window.removeEventListener("moying:auth-expired", onExpired);
      if (expiryTimer !== undefined) window.clearTimeout(expiryTimer);
    };
  }, [location.pathname, location.search, meQuery.data, navigate, queryClient]);

  if (meQuery.isLoading) return <LoadingScreen />;
  if (meQuery.error || !meQuery.data) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }
  return <Outlet />;
};

const NotFound = () => {
  const navigate = useNavigate();
  return (
    <Result
      status="404"
      title="页面不存在"
      subTitle="请检查地址，或返回项目列表继续工作。"
      extra={
        <Button type="primary" onClick={() => navigate("/projects")}>
          返回项目
        </Button>
      }
    />
  );
};

export const router = createBrowserRouter([
  {
    path: "/login",
    element: (
      <PageSuspense>
        <LoginPage />
      </PageSuspense>
    ),
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Navigate to="/projects" replace /> },
          {
            path: "/projects",
            element: (
              <PageSuspense>
                <ProjectPage />
              </PageSuspense>
            ),
          },
          {
            path: "/projects/new",
            element: (
              <PageSuspense>
                <ProjectCreatePage />
              </PageSuspense>
            ),
          },
          {
            path: "/projects/:projectId/scripts/:scriptId",
            element: (
              <PageSuspense>
                <ScriptPage />
              </PageSuspense>
            ),
          },
          {
            path: "/projects/:projectId/scripts/:scriptId/episodes",
            element: (
              <PageSuspense>
                <EpisodePage />
              </PageSuspense>
            ),
          },
          {
            path: "/episodes/:episodeId",
            element: (
              <PageSuspense>
                <EpisodeDetailPage />
              </PageSuspense>
            ),
          },
          {
            path: "/episodes/:episodeId/storyboard",
            element: (
              <PageSuspense>
                <StoryboardPage />
              </PageSuspense>
            ),
          },
          {
            path: "/assets",
            element: (
              <PageSuspense>
                <AssetPage />
              </PageSuspense>
            ),
          },
          {
            path: "/videos",
            element: (
              <PageSuspense>
                <VideoPage />
              </PageSuspense>
            ),
          },
          {
            path: "/jobs",
            element: (
              <PageSuspense>
                <JobPage />
              </PageSuspense>
            ),
          },
          {
            path: "/prompts",
            element: (
              <PageSuspense>
                <PromptManagePage />
              </PageSuspense>
            ),
          },
          {
            path: "/recycle-bin",
            element: (
              <PageSuspense>
                <RecycleBinPage />
              </PageSuspense>
            ),
          },
          {
            path: "/settings",
            element: (
              <PageSuspense>
                <SettingPage />
              </PageSuspense>
            ),
          },
          { path: "*", element: <NotFound /> },
        ],
      },
    ],
  },
]);
