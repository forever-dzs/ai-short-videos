import { PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Empty, Skeleton } from "antd";
import { useState } from "react";
import {
  deleteModelConfig,
  getModelConfigs,
  testAndCreateModelConfig,
  testAndUpdateModelConfig,
  testModelConfig,
  updateModelConfig,
} from "@/api/modelConfig";
import { AsyncState, PageHeader } from "@/components/common";
import {
  MODEL_TYPES,
  MODEL_TYPE_LABEL,
  type ModelType,
} from "@/interface/enums";
import type {
  ModelConfig,
  ModelConfigCreatePayload,
  ModelConfigUpdatePayload,
} from "@/interface/modelConfig";
import { ModelConfigDialog } from "@/pages/setting/components/ModelConfigDialog";
import { ModelConfigTable } from "@/pages/setting/components/ModelConfigTable";
import { ProtocolConfigGuide } from "@/pages/setting/components/ProtocolConfigGuide";
import { RevisionLimitsPanel } from "@/pages/setting/components/RevisionLimitsPanel";
import { getErrorMessage } from "@/utils/errorCode";
import "@/pages/setting/setting.css";

interface SaveModelConfigInput {
  id?: string;
  create?: ModelConfigCreatePayload;
  update?: ModelConfigUpdatePayload;
}

const SettingPage = () => {
  const { message, modal } = App.useApp();
  const queryClient = useQueryClient();
  const [dialogType, setDialogType] = useState<ModelType>("LLM");
  const [editingConfig, setEditingConfig] = useState<ModelConfig | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);

  const modelsQuery = useQuery({
    queryKey: ["model-configs", "settings"],
    queryFn: () =>
      getModelConfigs({
        page: 1,
        page_size: 100,
        include_internal: import.meta.env.VITE_USE_MOCK === "true",
      }),
  });
  const invalidateModels = () =>
    void queryClient.invalidateQueries({ queryKey: ["model-configs"] });
  const saveMutation = useMutation({
    mutationFn: async (input: SaveModelConfigInput) => {
      const saved =
        input.id && input.update
          ? await testAndUpdateModelConfig(input.id, input.update)
          : input.create
            ? await testAndCreateModelConfig(input.create)
            : null;
      if (!saved) throw new Error("缺少模型配置数据");
      return saved;
    },
    onSuccess: (_, input) => {
      message.success(input.id ? "模型配置已更新" : "模型配置已创建");
      setDialogOpen(false);
      setEditingConfig(null);
      invalidateModels();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const enableMutation = useMutation({
    mutationFn: ({
      config,
      enabled,
    }: {
      config: ModelConfig;
      enabled: boolean;
    }) => updateModelConfig(config.id, { enabled }),
    onSuccess: (_, variables) => {
      message.success(variables.enabled ? "模型配置已启用" : "模型配置已停用");
      invalidateModels();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteModelConfig(id),
    onSuccess: () => {
      message.success("模型配置已删除");
      invalidateModels();
    },
    onError: (error) => message.error(getErrorMessage(error)),
  });
  const test = async (config: ModelConfig) => {
    setTestingId(config.id);
    try {
      const result = await testModelConfig(config.id);
      if (result.status === "SUCCEEDED") {
        message.success(`连接成功，延迟 ${result.latency_ms ?? "--"}ms`);
      } else {
        message.error(
          `${result.error_code ?? "MODEL_CONFIG_INVALID"} · ${
            result.message ?? "连接测试失败"
          }`,
        );
      }
      invalidateModels();
    } catch (error) {
      message.error(getErrorMessage(error));
    } finally {
      setTestingId(null);
    }
  };

  const openCreate = (type: ModelType) => {
    setDialogType(type);
    setEditingConfig(null);
    setDialogOpen(true);
  };
  const openEdit = (config: ModelConfig) => {
    setDialogType(config.model_type);
    setEditingConfig(config);
    setDialogOpen(true);
  };

  const configs = modelsQuery.data?.items ?? [];

  return (
    <div className="page-wrap">
      <PageHeader
        title="设置"
        description="管理模型配置、生成默认值与重试策略。"
      />
      <Alert
        className="settings-intro-alert"
        type="info"
        showIcon
        message="模型配置"
        description="所有模型统一使用自定义 HTTP 协议配置。每个模型类型只能启用一个配置，启用前需测试成功。"
      />
      <AsyncState
        loading={modelsQuery.isLoading}
        error={modelsQuery.error}
        onRetry={() => void modelsQuery.refetch()}
      >
        <div className="settings-sections">
          {MODEL_TYPES.map((type) => {
            const group = configs.filter((config) => config.model_type === type);
            return (
              <section className="surface-card model-config-section" key={type}>
                <div className="section-heading">
                  <div>
                    <span className="eyebrow">{type}</span>
                    <h2>{MODEL_TYPE_LABEL[type]}</h2>
                  </div>
                  <div className="section-actions">
                    <ProtocolConfigGuide modelType={type} />
                    <Button icon={<PlusOutlined />} onClick={() => openCreate(type)}>
                      新增
                    </Button>
                  </div>
                </div>
                {modelsQuery.isFetching ? (
                  <Skeleton active paragraph={{ rows: 3 }} />
                ) : group.length === 0 ? (
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={`${MODEL_TYPE_LABEL[type]}尚未配置`}
                  >
                    <Button type="primary" onClick={() => openCreate(type)}>
                      新增配置
                    </Button>
                  </Empty>
                ) : (
                  <ModelConfigTable
                    configs={group}
                    testingId={testingId}
                    enablingId={
                      enableMutation.isPending
                        ? (enableMutation.variables?.config.id ?? null)
                        : null
                    }
                    onEdit={openEdit}
                    onTest={(config) => void test(config)}
                    onEnabledChange={(config, enabled) =>
                      enableMutation.mutate({ config, enabled })
                    }
                    onDelete={(config) =>
                      modal.confirm({
                        title: `删除 ${config.provider} / ${config.model_name}？`,
                        content: config.is_default
                          ? "这是当前类型的默认配置。删除后需重新选择默认配置。"
                          : "删除后使用该配置的新任务将不可提交。",
                        okText: "确认删除",
                        okButtonProps: { danger: true },
                        onOk: () => deleteMutation.mutateAsync(config.id),
                      })
                    }
                  />
                )}
              </section>
            );
          })}
        </div>
      </AsyncState>
      <RevisionLimitsPanel />
      <ModelConfigDialog
        open={dialogOpen}
        modelType={dialogType}
        config={editingConfig}
        loading={saveMutation.isPending}
        onClose={() => {
          setDialogOpen(false);
          setEditingConfig(null);
        }}
        onSubmit={(payload) => {
          if (editingConfig) {
            saveMutation.mutate({ id: editingConfig.id, update: payload });
          } else {
            saveMutation.mutate({
              create: payload as ModelConfigCreatePayload,
            });
          }
        }}
      />
    </div>
  );
};

export default SettingPage;
