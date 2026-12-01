import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Progress } from "antd";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getModelConfigs } from "@/api/modelConfig";
import { getActiveJobs } from "@/api/job";
import { getNovel, getNovels, parseNovel, uploadNovel } from "@/api/novel";
import { createProject, getProject, updateProject } from "@/api/project";
import { generateScript, getProjectScripts } from "@/api/script";
import { AsyncState, PageHeader } from "@/components/common";
import { useParamLock } from "@/hooks/common/useParamLock";
import { useJobWatcher } from "@/hooks/job/useJobWatcher";
import { createIdempotencyKey } from "@/http";
import type { Novel } from "@/interface/novel";
import type { Project } from "@/interface/project";
import {
  CreateFlowStatus,
  type CreateStepState,
} from "@/pages/projectCreate/components/CreateFlowStatus";
import { NovelChapterPreview } from "@/pages/projectCreate/components/NovelChapterPreview";
import { NovelUploadCard } from "@/pages/projectCreate/components/NovelUploadCard";
import { parseTerminalAction } from "@/pages/projectCreate/parseTerminal";
import { selectCreateFlowResume } from "@/pages/projectCreate/resume";
import { ProjectSetupForm } from "@/pages/projectCreate/components/ProjectSetupForm";
import {
  clearProjectCreateSession,
  readProjectCreateSession,
  writeProjectCreateSession,
  type ProjectCreatePhase,
} from "@/pages/projectCreate/session";
import { projectCreatePath } from "@/pages/project/flowNavigation";
import type { CreateFormValues } from "@/pages/projectCreate/types";
import { useAppStore } from "@/stores/appStore";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/projectCreate/projectCreate.css";

const fallbackProjectName = (filename: string): string =>
  filename.replace(/\.[^.]+$/, "").trim().slice(0, 60) || "未命名项目";

const ProjectCreatePage = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { message } = App.useApp();
  const preferences = useAppStore((state) => state.generation_preferences);
  const [searchParams] = useSearchParams();
  const [storedSession] = useState(readProjectCreateSession);
  const explicitProjectId = searchParams.get("projectId");
  const explicitJobId = searchParams.get("job_id");
  const restoredSession =
    storedSession &&
    storedSession.phase !== "idle" &&
    (!explicitProjectId || storedSession.projectId === explicitProjectId) &&
    (!explicitJobId || storedSession.scriptJobId === explicitJobId)
      ? storedSession
      : null;
  const initialProjectId = explicitProjectId ?? restoredSession?.projectId ?? null;
  const initialScriptJobId =
    explicitJobId ?? restoredSession?.scriptJobId ?? null;
  const initialParseJobId = restoredSession?.parseJobId ?? null;
  const initialPhase: ProjectCreatePhase = initialScriptJobId
    ? "generating"
    : (restoredSession?.phase ?? (initialParseJobId ? "parsing" : "idle"));
  const initialEpisodeCount =
    restoredSession?.episodeCount ?? preferences.episode_count;

  const [projectId, setProjectId] = useState<string | null>(initialProjectId);
  const [novelId, setNovelId] = useState<string | null>(
    restoredSession?.novelId ?? null,
  );
  const [file, setFile] = useState<File | null>(null);
  const [novel, setNovel] = useState<Novel | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [parseProgress, setParseProgress] = useState<number | null>(null);
  const [parseStage, setParseStage] = useState<string | null>(null);
  const [parseJobId, setParseJobId] = useState<string | null>(initialParseJobId);
  const [parseKey, setParseKey] = useState<string | null>(
    restoredSession?.parseKey ?? null,
  );
  const [scriptJobId, setScriptJobId] = useState<string | null>(
    initialScriptJobId,
  );
  const [scriptKey, setScriptKey] = useState<string | null>(
    restoredSession?.scriptKey ?? null,
  );
  const [phase, setPhase] = useState<ProjectCreatePhase>(initialPhase);
  const [episodeCount, setEpisodeCount] = useState(initialEpisodeCount);
  const [activeStep, setActiveStep] = useState(
    initialPhase === "generating"
      ? 4
      : initialPhase === "parsing" || initialPhase === "starting_script"
        ? 3
        : 0,
  );
  const lock = useParamLock();
  const [form] = Form.useForm<CreateFormValues>();
  const mountedRef = useRef(false);
  const scriptStartRef = useRef(false);
  const handledParseTerminalRef = useRef(new Set<string>());
  const handledScriptTerminalRef = useRef(new Set<string>());
  const startScriptRef = useRef<() => Promise<void>>(async () => undefined);

  const projectQuery = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => getProject(projectId as string),
    enabled: Boolean(projectId),
  });
  const novelsQuery = useQuery({
    queryKey: ["novels", projectId],
    queryFn: () => getNovels(projectId as string),
    enabled: Boolean(projectId),
  });
  const modelsQuery = useQuery({
    queryKey: ["model-configs", "LLM"],
    queryFn: () =>
      getModelConfigs({
        model_type: "LLM",
        page: 1,
        page_size: 20,
        include_internal: import.meta.env.VITE_USE_MOCK === "true",
      }),
  });
  const activeCreateJobQuery = useQuery({
    queryKey: ["jobs", "active-project-create", projectId],
    queryFn: () => getActiveJobs({ project_id: projectId as string }),
    enabled: Boolean(projectId) && phase === "idle",
    staleTime: 0,
    refetchInterval: phase === "idle" ? 3_000 : false,
  });

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!projectId || phase === "idle") return;
    writeProjectCreateSession({
      phase,
      projectId,
      novelId,
      parseJobId,
      scriptJobId,
      parseKey,
      scriptKey,
      episodeCount,
    });
  }, [
    episodeCount,
    novelId,
    parseJobId,
    parseKey,
    phase,
    projectId,
    scriptJobId,
    scriptKey,
  ]);

  useEffect(() => {
    if (projectQuery.data) {
      form.setFieldsValue({
        project_name: projectQuery.data.name,
        description: projectQuery.data.description ?? "",
      });
    }
  }, [form, projectQuery.data]);

  useEffect(() => {
    if (!projectId || phase !== "idle") return;
    const resume = selectCreateFlowResume(activeCreateJobQuery.data);
    if (!resume) return;
    if (resume.phase === "generating") {
      setScriptJobId(resume.job.id);
      setPhase("generating");
      setActiveStep(4);
      writeProjectCreateSession({
        phase: "generating",
        projectId,
        novelId,
        parseJobId: null,
        scriptJobId: resume.job.id,
        parseKey: null,
        scriptKey: scriptKey,
        episodeCount,
      });
      return;
    }
    setParseJobId(resume.job.id);
    setPhase("parsing");
    setActiveStep(3);
    writeProjectCreateSession({
      phase: "parsing",
      projectId,
      novelId,
      parseJobId: resume.job.id,
      scriptJobId: null,
      parseKey: parseKey,
      scriptKey: null,
      episodeCount,
    });
  }, [
    activeCreateJobQuery.data,
    episodeCount,
    novelId,
    parseKey,
    phase,
    projectId,
    scriptKey,
  ]);

  useEffect(() => {
    const existingNovel = novelsQuery.data?.[0] ?? null;
    if (existingNovel) {
      setNovel(existingNovel);
      setNovelId(existingNovel.id);
    }
  }, [novelsQuery.data]);

  const cacheProject = (project: Project) => {
    queryClient.setQueryData(["project", project.id], project);
  };

  const resetFlowState = () => {
    if (!mountedRef.current) return;
    setPhase("idle");
    setParseJobId(null);
    setParseKey(null);
    setScriptJobId(null);
    setScriptKey(null);
    setParseProgress(null);
    setParseStage(null);
    setActiveStep(0);
    scriptStartRef.current = false;
    lock.unlock();
    clearProjectCreateSession();
  };

  const failFlow = (error: unknown, fallbackMessage: string) => {
    if (!mountedRef.current) return;
    resetFlowState();
    message.error(getErrorMessage(error) || fallbackMessage);
  };

  startScriptRef.current = async () => {
    if (scriptStartRef.current || !projectId || !novelId) return;
    scriptStartRef.current = true;
    const requestKey = scriptKey ?? createIdempotencyKey();
    if (!scriptKey) setScriptKey(requestKey);
    setPhase("starting_script");
    setActiveStep(4);

    try {
      const accepted = await generateScript(
        projectId,
        {
          novel_id: novelId,
          episode_count: episodeCount,
        },
        requestKey,
      );
      if (!mountedRef.current) {
        writeProjectCreateSession({
          phase: "generating",
          projectId,
          novelId,
          parseJobId: null,
          scriptJobId: accepted.job_id,
          parseKey: null,
          scriptKey: requestKey,
          episodeCount,
        });
        return;
      }
      writeProjectCreateSession({
        phase: "generating",
        projectId,
        novelId,
        parseJobId: null,
        scriptJobId: accepted.job_id,
        parseKey: null,
        scriptKey: requestKey,
        episodeCount,
      });
      setScriptJobId(accepted.job_id);
      setPhase("generating");
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    } catch (error) {
      failFlow(error, "剧本生成任务提交失败");
    }
  };

  useEffect(() => {
    if (phase === "starting_script" && projectId && novelId) {
      void startScriptRef.current();
    }
  }, [novelId, phase, projectId]);

  const parseQuery = useJobWatcher(parseJobId, {
    enabled: phase === "parsing",
    onUpdate: (job) => {
      setActiveStep(3);
      setParseProgress(job.progress ?? 0);
      setParseStage(job.stage ?? "正在解析小说");
    },
    onTerminal: (job) => {
      if (handledParseTerminalRef.current.has(job.id)) return;
      handledParseTerminalRef.current.add(job.id);
      const terminalAction = parseTerminalAction(job.status);
      if (terminalAction === "succeeded") {
        void (async () => {
          try {
            if (!novelId) throw new Error("小说记录不存在");
            const parsed = await getNovel(novelId);
            if (!mountedRef.current) return;
            setNovel(parsed);
            setNovelId(parsed.id);
            setParseProgress(100);
            setParseStage("小说解析完成");
            setParseJobId(null);
            setParseKey(null);
            queryClient.setQueryData(["novels", projectId], [parsed]);
            setPhase("starting_script");
          } catch (error) {
            failFlow(error, "小说解析结果读取失败");
          }
        })();
        return;
      }
      if (terminalAction === "cancelled") {
        resetFlowState();
        message.info("小说解析任务已取消，可重新发起解析");
        return;
      }
      failFlow(
        new Error(job.error_message ?? "小说解析失败"),
        "小说解析失败",
      );
    },
  });

  const scriptQuery = useJobWatcher(scriptJobId, {
    enabled: phase === "generating",
    onTerminal: (job) => {
      if (handledScriptTerminalRef.current.has(job.id)) return;
      handledScriptTerminalRef.current.add(job.id);
      if (job.status === "SUCCEEDED" && projectId) {
        clearProjectCreateSession();
        void getProjectScripts(projectId)
          .then((scripts) => {
            if (scripts[0]) {
              navigate(`/projects/${projectId}/scripts/${scripts[0].id}`, {
                replace: true,
              });
            } else {
              lock.unlock();
            }
          })
          .catch((error) => failFlow(error, "剧本结果读取失败"));
        return;
      }
      if (job.status === "FAILED") {
        failFlow(
          new Error(job.error_message ?? "剧本生成失败"),
          "剧本生成失败",
        );
        if (projectId) {
          navigate(projectCreatePath(projectId), { replace: true });
        }
        return;
      }
      resetFlowState();
      if (mountedRef.current) message.info("剧本生成任务已取消");
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async (nextFile: File) => {
      setUploadProgress(0);
      setActiveStep(1);
      const values = form.getFieldsValue();
      let currentProject = projectQuery.data ?? null;
      let currentProjectId = projectId;

      if (!currentProjectId || !currentProject) {
        currentProject = await createProject({
          name: values.project_name?.trim() || fallbackProjectName(nextFile.name),
          description: values.description?.trim() || null,
        });
        currentProjectId = currentProject.id;
        setProjectId(currentProject.id);
        cacheProject(currentProject);
        queryClient.setQueryData(["novels", currentProject.id], []);
        form.setFieldValue("project_name", currentProject.name);
        void queryClient.invalidateQueries({ queryKey: ["projects"] });
      }

      if (!currentProjectId) throw new Error("项目创建失败");
      setActiveStep(2);
      const uploaded = await uploadNovel(
        currentProjectId,
        nextFile,
        setUploadProgress,
      );
      setUploadProgress(100);
      setNovel(uploaded);
      setNovelId(uploaded.id);
      queryClient.setQueryData(["novels", currentProjectId], [uploaded]);
      return uploaded;
    },
    onSuccess: () => message.success("小说上传完成"),
    onError: (error) => {
      setUploadProgress(null);
      setActiveStep(0);
      message.error(getErrorMessage(error));
    },
  });

  const startFlowMutation = useMutation({
    mutationFn: async (values: CreateFormValues) => {
      lock.lock();
      if (!projectId) throw new Error("请先上传小说文件");
      if (!novelId) throw new Error("小说尚未上传完成");

      const nextName = values.project_name.trim();
      const nextDescription = values.description.trim();
      const project = projectQuery.data;
      if (
        project &&
        (project.name !== nextName ||
          (project.description ?? "") !== nextDescription)
      ) {
        const updated = await updateProject(projectId, {
          name: nextName,
          description: nextDescription || null,
        });
        cacheProject(updated);
      }

      setEpisodeCount(values.episode_count);
      setActiveStep(3);
      setParseProgress(0);
      setParseStage("准备解析小说");

      if (novel?.parse_status === "PARSED") {
        setParseProgress(100);
        setParseStage("小说解析完成");
        setPhase("starting_script");
        return;
      }

      const requestKey = parseKey ?? createIdempotencyKey();
      if (!parseKey) setParseKey(requestKey);
      setPhase("parsing");
      if (parseJobId) return;

      const accepted = await parseNovel(
        novelId,
        {
          episode_count: values.episode_count,
        },
        requestKey,
      );
      writeProjectCreateSession({
        phase: "parsing",
        projectId,
        novelId,
        parseJobId: accepted.job_id,
        scriptJobId: null,
        parseKey: requestKey,
        scriptKey: null,
        episodeCount: values.episode_count,
      });
      setParseJobId(accepted.job_id);
    },
    onError: (error) => failFlow(error, "小说解析任务提交失败"),
  });

  const hasLlm = (modelsQuery.data?.items ?? []).some((config) => config.enabled);
  const busy = phase !== "idle" || lock.locked || startFlowMutation.isPending;
  const flowStep =
    phase === "parsing"
      ? 3
      : phase === "starting_script" || phase === "generating"
        ? 4
        : activeStep;
  const stepState = (step: number): CreateStepState => {
    if (flowStep > step) return "done";
    if (flowStep === step) return busy ? "active" : "done";
    return "idle";
  };
  const steps = [
    { key: "project", label: "创建项目", state: stepState(1) },
    { key: "upload", label: "上传小说", state: stepState(2) },
    { key: "parse", label: "解析章节", state: stepState(3) },
    { key: "script", label: "生成剧本", state: stepState(4) },
  ];
  const canGenerate =
    Boolean(novel) &&
    !uploadMutation.isPending &&
    !busy &&
    hasLlm;
  const flowError = uploadMutation.error ?? startFlowMutation.error;
  const showChapters = Boolean(novel && novel.chapters.length > 0);
  const generationActions = (
    <div className="create-action-panel">
      <div className="form-submit-row">
        <Button
          type="primary"
          size="large"
          htmlType="submit"
          form="project-create-form"
          loading={busy}
          disabled={!canGenerate}
          block
        >
          生成剧本
        </Button>
      </div>
      {flowError && (
        <Alert
          type="error"
          showIcon
          message="操作未完成"
          description={getErrorMessage(flowError)}
        />
      )}
    </div>
  );

  return (
    <div className="page-wrap">
      <PageHeader
        title="新建项目"
        description="上传小说、填写创作参数，然后在当前页面完成解析与剧本生成。"
        extra={<Button onClick={() => navigate("/projects")}>返回项目</Button>}
      />
      <AsyncState
        loading={projectQuery.isLoading || novelsQuery.isLoading}
        error={projectQuery.error ?? novelsQuery.error}
        onRetry={() => {
          void projectQuery.refetch();
          void novelsQuery.refetch();
        }}
      >
        <div className="create-page-grid">
          <div className="create-main-stack">
            <section className="surface-card upload-section">
              <div className="section-heading">
                <div>
                  <span className="eyebrow">01 · 小说原文</span>
                  <h2>上传小说并生成剧本</h2>
                </div>
                <span className="soft-label">TXT / DOCX / MD</span>
              </div>
              <NovelUploadCard
                file={file}
                novel={novel}
                uploading={uploadMutation.isPending}
                uploadFailed={uploadMutation.isError}
                parsing={phase === "parsing"}
                uploadProgress={uploadProgress}
                parseProgress={parseProgress}
                onFile={(nextFile) => {
                  setFile(nextFile);
                  setNovel(null);
                  setNovelId(null);
                  setScriptJobId(null);
                  setParseProgress(null);
                  setParseStage(null);
                  setPhase("idle");
                  if (!form.getFieldValue("project_name")?.trim()) {
                    form.setFieldValue(
                      "project_name",
                      fallbackProjectName(nextFile.name),
                    );
                  }
                  uploadMutation.mutate(nextFile);
                }}
              />

              {phase === "parsing" && (
                <div className="parse-progress-panel">
                  <div className="parse-progress-copy">
                    <span>{parseStage ?? parseQuery.data?.stage ?? "正在解析小说"}</span>
                    <strong>{Math.round(parseProgress ?? parseQuery.data?.progress ?? 0)}%</strong>
                  </div>
                  <Progress
                    percent={Math.round(parseProgress ?? parseQuery.data?.progress ?? 0)}
                    showInfo={false}
                    status="active"
                  />
                </div>
              )}

              {showChapters && <NovelChapterPreview novel={novel} />}
            </section>

            <ProjectSetupForm
              form={form}
              busy={busy}
              hasLlm={hasLlm}
              modelsLoading={modelsQuery.isLoading}
              initialValues={{
                project_name: projectQuery.data?.name ?? "",
                description: projectQuery.data?.description ?? "",
                episode_count: episodeCount,
              }}
              footer={generationActions}
              onGoSettings={() => navigate("/settings")}
              onSubmit={(values) => startFlowMutation.mutate(values)}
            />
          </div>

          <aside className="create-side">
            <CreateFlowStatus
              steps={steps}
              job={scriptQuery.data ?? null}
            />
            <div className="info-card">
              <span className="eyebrow">处理说明</span>
              <ol>
                <li>选择小说后立即上传文件</li>
                <li>上传完成后点击生成剧本</li>
                <li>离开页面会暂停解析轮询</li>
                <li>离开页面会暂停任务轮询</li>
              </ol>
              <p>解析和剧本生成任务都会保留，回到本页后继续获取进度。</p>
            </div>
          </aside>
        </div>
      </AsyncState>
    </div>
  );
};

export default ProjectCreatePage;
