import { App, Button, Space, Tag } from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { getScript, saveScript, splitScriptEpisodes } from "@/api/script";
import { getScriptEpisodes } from "@/api/episode";
import { getActiveJobs } from "@/api/job";
import {
  AsyncState,
  PageHeader,
  VersionConflictModal,
  type VersionConflictState,
} from "@/components/common";
import { JobProgress } from "@/components/job";
import {
  getWorkflowJobFeedback,
  invalidateActiveWorkflowJobs,
  useActiveWorkflowJob,
} from "@/hooks/job";
import { useParamLock } from "@/hooks/common/useParamLock";
import type { Job } from "@/interface/job";
import type { Script } from "@/interface/script";
import {
  clearProjectCreateSession,
  readProjectCreateSession,
} from "@/pages/projectCreate/session";
import { projectCreatePath } from "@/pages/project/flowNavigation";
import { ScriptEditor } from "@/pages/script/components/ScriptEditor";
import { getErrorMessage, isApiError } from "@/utils/errorCode";
import { readJson, removeKey, writeJson } from "@/utils/storage";

interface LocalDraft {
  content: string;
  saved_at: string;
}

const ScriptPage = () => {
  const { projectId, scriptId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message, modal } = App.useApp();
  const lock = useParamLock();
  const [content, setContent] = useState("");
  const [baseVersion, setBaseVersion] = useState(1);
  const [editing, setEditing] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [conflict, setConflict] = useState<VersionConflictState | null>(null);
  const initializedKey = useRef("");
  const shouldSplit = useRef(false);
  const resetDownstream = useRef(false);

  const generationJob = useActiveWorkflowJob(
    { scriptId },
    {
      jobTypes: ["GENERATE_SCRIPT"],
      onTerminal: (job: Job) => {
        const feedback = getWorkflowJobFeedback(job, {
          success: "剧本生成完成",
          failure: "剧本生成失败",
          cancelled: "剧本生成任务已取消",
        });
        message[feedback.type](feedback.content);
        lock.unlock();
        void queryClient.invalidateQueries({ queryKey: ["script", scriptId] });
        void queryClient.invalidateQueries({ queryKey: ["episodes", scriptId] });
      },
    },
  );

  const splitJob = useActiveWorkflowJob(
    { scriptId },
    {
      jobTypes: ["SCRIPT_SPLIT_EPISODES"],
      onTerminal: (job: Job) => {
        const feedback = getWorkflowJobFeedback(job, {
          success: "剧本已拆分剧集",
          failure: "剧本拆分失败",
          cancelled: "剧本拆分任务已取消",
        });
        message[feedback.type](feedback.content);
        if (job.status === "SUCCEEDED") {
          void queryClient.invalidateQueries({
            queryKey: ["episodes", scriptId],
          });
          navigate(`/projects/${projectId}/scripts/${scriptId}/episodes`);
        } else {
          lock.unlock();
        }
      },
    },
  );

  const scriptQuery = useQuery({
    queryKey: ["script", scriptId],
    queryFn: () => getScript(scriptId as string),
    enabled: Boolean(scriptId),
  });
  const episodesQuery = useQuery({
    queryKey: ["episodes", scriptId, { page: 1, page_size: 100 }],
    queryFn: () => getScriptEpisodes(scriptId as string, { page: 1, page_size: 100 }),
    enabled: Boolean(scriptId),
  });

  useEffect(() => {
    if (projectId && scriptQuery.data?.status === "READY") {
      const session = readProjectCreateSession();
      if (session?.projectId === projectId) clearProjectCreateSession();
    }
  }, [projectId, scriptQuery.data?.status]);
  useEffect(() => {
    if (
      projectId &&
      scriptQuery.data &&
      scriptQuery.data.status !== "READY"
    ) {
      navigate(projectCreatePath(projectId), { replace: true });
    }
  }, [navigate, projectId, scriptQuery.data]);

  const draftKey = scriptId ? `moying:draft:script:${scriptId}:${baseVersion}` : "";

  useEffect(() => {
    const script = scriptQuery.data;
    if (!script || !scriptId) return;
    const key = `${script.id}:${script.version}`;
    if (initializedKey.current === key) return;
    initializedKey.current = key;
    const draft = readJson<LocalDraft | null>(
      `moying:draft:script:${script.id}:${script.version}`,
      null,
    );
    setContent(draft?.content ?? script.content_markdown);
    setBaseVersion(script.version);
    setDirty(Boolean(draft && draft.content !== script.content_markdown));
  }, [scriptId, scriptQuery.data]);

  useEffect(() => {
    if (!dirty || !scriptId || !content) return undefined;
    const timer = window.setInterval(() => {
      const saved = writeJson<LocalDraft>(draftKey, {
        content,
        saved_at: new Date().toISOString(),
      });
      if (!saved) message.warning("本地草稿保存失败，请手动保存到服务端");
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [content, dirty, draftKey, message, scriptId]);

  const persist = async (forceVersion?: number, split = false): Promise<Script | null> => {
    if (!scriptId) return null;
    if (!content.trim()) {
      message.error("剧本内容不能为空");
      return null;
    }
    if (split) {
      try {
        const activeJobs = await getActiveJobs({ script_id: scriptId });
        if (activeJobs.length > 0) {
          message.warning("下游任务正在进行中，请等待完成再进行此操作");
          return null;
        }
      } catch (error) {
        message.error(getErrorMessage(error));
        return null;
      }
    }
    lock.lock();
    try {
      const saved = await saveScript(scriptId, {
        content_markdown: content,
        base_version: forceVersion ?? baseVersion,
      });
      removeKey(draftKey);
      setBaseVersion(saved.version);
      setDirty(false);
      setEditing(false);
      queryClient.setQueryData(["script", scriptId], saved);
      initializedKey.current = `${saved.id}:${saved.version}`;
      message.success(`已保存 v${saved.version}`);
      if (split) {
        shouldSplit.current = true;
        await splitScriptEpisodes(scriptId, {
          source_script_version: saved.version,
          reset_downstream: resetDownstream.current,
        });
        await invalidateActiveWorkflowJobs(queryClient, { scriptId });
      } else {
        lock.unlock();
      }
      return saved;
    } catch (error) {
      lock.unlock();
      if (isApiError(error) && error.code === "JOB_ACTIVE") {
        message.warning("下游任务正在进行中，请等待完成再进行此操作");
      } else if (isApiError(error) && error.code === "VERSION_CONFLICT") {
        const details = error.details as
          | { current_version?: unknown }
          | undefined;
        setConflict({
          draft: content,
          latest:
            "正在读取服务端最新内容…",
          latestVersion:
            typeof details?.current_version === "number"
              ? details.current_version
              : baseVersion + 1,
        });
        try {
          const latest = await getScript(scriptId);
          setConflict({
            draft: content,
            latest: latest.content_markdown,
            latestVersion: latest.version,
          });
        } catch {
          // Keep the conflict dialog open with the local draft.
        }
      } else {
        message.error(getErrorMessage(error));
      }
      return null;
    }
  };

  const conflictMutation = useMutation({
    mutationFn: () =>
      persist(conflict?.latestVersion, shouldSplit.current),
    onSuccess: (saved) => {
      if (saved) setConflict(null);
    },
  });

  const handleSave = (split: boolean) => {
    shouldSplit.current = split;
    void persist(undefined, split);
  };

  const currentJob = generationJob.currentJob ?? splitJob.currentJob;
  const script = scriptQuery.data;
  const episodes = episodesQuery.data?.items ?? [];
  const hasEpisodes = (episodesQuery.data?.total ?? 0) > 0;
  const hasDownstream = episodes.some(
    (episode) =>
      episode.shot_total > 0 ||
      episode.video_segment_total > 0 ||
      episode.episode_video_total > 0,
  );
  const workflowJobInProgress =
    generationJob.query.isLoading ||
    splitJob.query.isLoading ||
    Boolean(
      currentJob &&
        !["SUCCEEDED", "FAILED", "CANCELLED"].includes(currentJob.status),
    );
  const actionLoading = lock.locked || workflowJobInProgress;
  const episodesReady =
    episodesQuery.isFetched && !episodesQuery.isFetching;

  if (script && script.status !== "READY") {
    return <div className="page-wrap" />;
  }

  return (
    <div className="page-wrap editor-page">
      <PageHeader
        title={script?.title ?? "剧本"}
        description="编辑 Markdown、保存版本并拆分剧集。本地草稿只保存正文，不保存凭证。"
        extra={
          <Space>
            <Button onClick={() => navigate("/projects")}>返回项目</Button>
            {hasEpisodes && (
              <Button
                loading={actionLoading}
                disabled={actionLoading}
                onClick={() =>
                  navigate(`/projects/${projectId}/scripts/${scriptId}/episodes`)
                }
              >
                进入分集
              </Button>
            )}
            <Button
              type="primary"
              onClick={() => {
                if (!hasDownstream) {
                  resetDownstream.current = false;
                  handleSave(true);
                  return;
                }
                modal.confirm({
                  title: "重新分集确认",
                  content:
                    "重新分集后，当前分集下的分镜、资产和视频会归档到历史版本，可在 7 天内恢复。是否继续？",
                  okText: "确认继续",
                  cancelText: "取消",
                  okButtonProps: { danger: true },
                  onOk: () => {
                    resetDownstream.current = true;
                    shouldSplit.current = true;
                    return persist(undefined, true);
                  },
                });
              }}
              loading={actionLoading}
              disabled={actionLoading || !content.trim() || !episodesReady}
            >
              保存并分集
            </Button>
          </Space>
        }
      />
      <AsyncState
        loading={scriptQuery.isLoading || episodesQuery.isLoading}
        error={scriptQuery.error ?? episodesQuery.error}
        onRetry={() => {
          void scriptQuery.refetch();
          void episodesQuery.refetch();
        }}
      >
        <div className="editor-toolbar">
          <Space size="middle">
            <Tag color="blue">v{baseVersion}</Tag>
            <span className="muted-text">
              已有 {episodesQuery.data?.total ?? 0} 集
            </span>
            {dirty && <Tag color="orange">本地草稿未保存</Tag>}
          </Space>
          <div className="toolbar-spacer" />
          <span className="muted-text">
            生成配置 {script?.episode_count ?? 0} 集
          </span>
        </div>
        {currentJob && (
          <div className="job-inline-card">
            <JobProgress job={currentJob} />
          </div>
        )}
        <ScriptEditor
          content={content}
          editing={editing}
          onChange={(value) => {
            setContent(value);
            setDirty(true);
          }}
          onEditingChange={setEditing}
        />
      </AsyncState>
      <VersionConflictModal
        conflict={conflict}
        loading={conflictMutation.isPending}
        onCancel={() => setConflict(null)}
        onConfirm={() => conflictMutation.mutate()}
        onUseLatest={() => {
          if (!conflict) return;
          setContent(conflict.latest);
          setBaseVersion(conflict.latestVersion);
          setDirty(false);
          setEditing(false);
          removeKey(draftKey);
          initializedKey.current = `${scriptId}:${conflict.latestVersion}`;
          setConflict(null);
        }}
      />
    </div>
  );
};

export default ScriptPage;
