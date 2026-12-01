import { Form, Input, Modal, Switch, Tag } from "antd";
import { useEffect, useRef } from "react";
import type {
  ModelConfig,
  ModelConfigCreatePayload,
  ModelConfigUpdatePayload,
} from "@/interface/modelConfig";
import { MODEL_TYPE_LABEL, type ModelType } from "@/interface/enums";
import {
  parseProtocol,
  protocolForConfig,
} from "@/pages/setting/modelConfigProtocol";

interface ModelConfigDialogProps {
  open: boolean;
  modelType: ModelType;
  config: ModelConfig | null;
  loading: boolean;
  onClose: () => void;
  onSubmit: (
    payload: ModelConfigCreatePayload | ModelConfigUpdatePayload,
  ) => void;
}

interface FormValues {
  model_name: string;
  api_key: string;
  enabled: boolean;
  protocol_config: string;
}

const formatProtocol = (config: ModelConfig | null, modelType: ModelType) =>
  JSON.stringify(protocolForConfig(config, modelType), null, 2);

export const ModelConfigDialog = ({
  open,
  modelType,
  config,
  loading,
  onClose,
  onSubmit,
}: ModelConfigDialogProps) => {
  const [form] = Form.useForm<FormValues>();
  const previousOpen = useRef(false);
  const effectiveModelType = config?.model_type ?? modelType;

  useEffect(() => {
    if (open && !previousOpen.current) {
      form.setFieldsValue({
        model_name: config?.model_name ?? "",
        api_key: config?.api_key_masked ?? "",
        enabled: config?.enabled ?? false,
        protocol_config: formatProtocol(config, effectiveModelType),
      });
    }
    previousOpen.current = open;
  }, [config, effectiveModelType, form, open]);

  const buildPayload = async () => {
    const values = await form.validateFields();
    const apiKeyValue = values.api_key?.trim() ?? "";
    const resolvedApiKey =
      config && apiKeyValue === config.api_key_masked ? "" : apiKeyValue;
    const base = {
      provider: "custom-http",
      model_type: effectiveModelType,
      model_name: values.model_name.trim(),
      base_url: null,
      protocol_config: parseProtocol(values.protocol_config),
      enabled: values.enabled ?? true,
    };
    if (!config) {
      return {
        ...base,
        api_key: resolvedApiKey,
        is_default: false,
      } satisfies ModelConfigCreatePayload;
    }
    const update: ModelConfigUpdatePayload = { ...base };
    if (resolvedApiKey) {
      update.api_key = resolvedApiKey;
    }
    return update;
  };

  const submit = async () => {
    onSubmit(await buildPayload());
  };

  return (
    <Modal
      title={config ? "修改模型配置" : "新增模型配置"}
      open={open}
      width={760}
      okText="测试并保存"
      cancelText="取消"
      confirmLoading={loading}
      onCancel={onClose}
      onOk={() => void submit()}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{
          model_name: config?.model_name ?? "",
          api_key: config?.api_key_masked ?? "",
          enabled: config?.enabled ?? false,
          protocol_config: formatProtocol(config, effectiveModelType),
        }}
      >
        <div className="readonly-model-type">
          <div>
            <span className="field-label">模型类型</span>
            <span className="muted-text">由当前模型分组固定</span>
          </div>
          <div className="readonly-model-tags">
            <Tag color="blue">{MODEL_TYPE_LABEL[effectiveModelType]}</Tag>
            {config && config.provider !== "custom-http" && (
              <Tag color="orange">保存后转为自定义接口</Tag>
            )}
          </div>
        </div>
        <Form.Item
          label="模型名称"
          name="model_name"
          rules={[{ required: true, message: "请输入模型名称" }]}
          extra="填写接口要求的模型 ID 或自定义标识。"
        >
          <Input placeholder="例如 gpt-4.1-mini" />
        </Form.Item>
        <Form.Item
          label="协议配置"
          name="protocol_config"
          rules={[
            {
              validator: async (_, value: string) => {
                if (!value?.trim()) throw new Error("请输入协议配置");
                try {
                  parseProtocol(value);
                } catch (error) {
                  throw new Error(
                    error instanceof Error ? error.message : "协议配置 JSON 无效",
                  );
                }
              },
            },
          ]}
          extra="填写完整接口 URL、请求模板、鉴权方式和响应字段路径。"
        >
          <Input.TextArea
            className="protocol-config-input"
            rows={15}
            spellCheck={false}
            placeholder='{"endpoint_url":"https://api.example.com/v1/chat/completions"}'
          />
        </Form.Item>
        <Form.Item
          label="API Key"
          name="api_key"
          required
          rules={[
            {
              validator: (_, value: string) =>
                value?.trim()
                  ? Promise.resolve()
                  : Promise.reject(new Error("请输入 API Key")),
            },
          ]}
          extra={
            config
              ? "保留掩码表示不修改原 API Key。"
              : "API Key 加密保存，不写入协议配置 JSON。"
          }
        >
          {config ? (
            <Input autoComplete="off" placeholder="输入新的 Provider API Key" />
          ) : (
            <Input.Password
              autoComplete="new-password"
              placeholder="输入 Provider API Key"
            />
          )}
        </Form.Item>
        <div className="protocol-save-hint">
          保存前会执行真实连接测试。测试失败时不会创建配置，修改也不会覆盖原配置。
        </div>
        <div className="form-switch-row">
          <Form.Item
            label="启用"
            name="enabled"
            valuePropName="checked"
            extra={
              config
                ? "每个类型只能启用一个配置；启用后用于新任务。"
                : "保存并测试成功后可在此配置的列表中启用。"
            }
          >
            <Switch disabled={!config} />
          </Form.Item>
        </div>
      </Form>
    </Modal>
  );
};
