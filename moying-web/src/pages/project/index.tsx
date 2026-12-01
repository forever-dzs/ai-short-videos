import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Skeleton } from "antd";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { getProjects } from "@/api/project";
import { batchDeleteResources } from "@/api/resource";
import { getScriptEpisodes } from "@/api/episode";
import { getActiveJobs } from "@/api/job";
import { getProjectScripts } from "@/api/script";
import { BatchDeleteResultModal, BatchToolbar } from "@/components/batch";
import { AsyncState } from "@/components/common";
import { PageHeader } from "@/components/common/PageHeader";
import { useSelection } from "@/hooks/common/useSelection";
import type { BatchDeleteResult } from "@/interface/common";
import { projectEntryPath } from "@/pages/project/flowNavigation";
import { ProjectCard } from "@/pages/project/components/ProjectCard";
import { ProjectKpi } from "@/pages/project/components/ProjectKpi";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/project/project.css";

const ProjectPage = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { modal } = App.useApp();
  const [deleteResult, setDeleteResult] = useState<BatchDeleteResult | null>(null);
  const selection = useSelection("PROJECT");
  const projectsQuery = useQuery({
    queryKey: ["projects", { page: 1, page_size: 20 }],
    queryFn: () => getProjects({ page: 1, page_size: 20 }),
  });

  const deleteMutation = useMutation({
    mutationFn: () =>
      batchDeleteResources({
        items: selection.selectedIds.map((resource_id) => ({
          resource_type: "PROJECT",
          resource_id,
        })),
      }),
    onSuccess: (result) => {
      setDeleteResult(result);
      selection.exit();
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });

  const openProject = async (projectId: string) => {
    const scripts = await queryClient.fetchQuery({
      queryKey: ["scripts", projectId],
      queryFn: () => getProjectScripts(projectId),
    });
    const latestScript = scripts[0];
    const episodes =
      latestScript?.status === "READY"
        ? (
            await queryClient.fetchQuery({
              queryKey: [
                "episodes",
                latestScript.id,
                { page: 1, page_size: 100 },
              ],
              queryFn: () =>
                getScriptEpisodes(latestScript.id, {
                  page: 1,
                  page_size: 100,
                }),
            })
          ).items
        : [];
    const activeJobs =
      latestScript?.status === "READY"
        ? (
            await queryClient.fetchQuery({
              queryKey: ["jobs", "active-split", projectId],
              queryFn: () => getActiveJobs({ script_id: latestScript.id }),
            })
          )
        : [];
    const hasActiveSplit = activeJobs.some(
      (job) =>
        job.job_type === "SCRIPT_SPLIT_EPISODES" &&
        !["SUCCEEDED", "FAILED", "CANCELLED"].includes(job.status) &&
        job.input_summary.script_id === latestScript?.id,
    );
    navigate(projectEntryPath(projectId, latestScript, episodes, hasActiveSplit));
  };

  const requestDelete = () => {
    modal.confirm({
      title: `批量删除 ${selection.count} 个项目？`,
      content:
        "资源将先标记为软删除。存在运行中任务的项目会进入等待取消流程，不会被当作已删除。",
      okText: "确认删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: () => deleteMutation.mutateAsync(),
    });
  };

  const projects = projectsQuery.data?.items ?? [];

  return (
    <div className="page-wrap">
      <PageHeader
        title="项目"
        description="管理小说改编项目，所有进度字段均来自服务端快照。"
        extra={
          <>
            <BatchToolbar
              active={selection.active}
              count={selection.count}
              loading={deleteMutation.isPending}
              onEnter={selection.enter}
              onExit={selection.exit}
              onDelete={requestDelete}
            />
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => navigate("/projects/new")}
            >
              新建项目
            </Button>
          </>
        }
      />

      <AsyncState
        loading={projectsQuery.isLoading}
        error={projectsQuery.error}
        onRetry={() => void projectsQuery.refetch()}
      >
        {projects.length > 0 ? (
          <>
            <ProjectKpi projects={projects} />
            <div className="project-grid">
              {projects.map((project) => (
                <ProjectCard
                  key={project.id}
                  project={project}
                  selectionMode={selection.active}
                  selected={selection.selectedSet.has(project.id)}
                  onToggle={() => selection.toggle(project.id)}
                  onOpen={() => void openProject(project.id)}
                />
              ))}
              {!selection.active && (
                <button
                  className="new-project-card"
                  onClick={() => navigate("/projects/new")}
                >
                  <span className="new-project-plus">
                    <PlusOutlined />
                  </span>
                  <strong>新建项目</strong>
                  <span>上传小说，生成第一份剧本</span>
                </button>
              )}
            </div>
          </>
        ) : (
          <div className="empty-project-start">
            <Skeleton.Node active />
            <h2>从第一部长篇开始</h2>
            <p>上传 TXT、DOCX 或 MD 小说，墨影会带你完成剧本、分镜与视频。</p>
            <Button type="primary" onClick={() => navigate("/projects/new")}>
              新建项目
            </Button>
          </div>
        )}
      </AsyncState>

      {deleteMutation.error && (
        <div className="inline-error">{getErrorMessage(deleteMutation.error)}</div>
      )}
      <BatchDeleteResultModal
        result={deleteResult}
        open={Boolean(deleteResult)}
        onClose={() => setDeleteResult(null)}
      />
    </div>
  );
};

export default ProjectPage;
