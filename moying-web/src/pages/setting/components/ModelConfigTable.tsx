import {
  DeleteOutlined,
  EditOutlined,
  InfoCircleOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import { Button, Space, Switch, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import type { ModelConfig } from "@/interface/modelConfig";

interface ModelConfigTableProps {
  configs: ModelConfig[];
  testingId: string | null;
  enablingId: string | null;
  onEdit: (config: ModelConfig) => void;
  onDelete: (config: ModelConfig) => void;
  onTest: (config: ModelConfig) => void;
  onEnabledChange: (config: ModelConfig, enabled: boolean) => void;
}

const statusTag = (status: ModelConfig["last_test_status"]) => {
  if (status === "SUCCEEDED") return <Tag color="success">已连通</Tag>;
  if (status === "FAILED") return <Tag color="error">测试失败</Tag>;
  return <Tag>未测试</Tag>;
};

export const ModelConfigTable = ({
  configs,
  testingId,
  enablingId,
  onEdit,
  onDelete,
  onTest,
  onEnabledChange,
}: ModelConfigTableProps) => {
  const columns: ColumnsType<ModelConfig> = [
    {
      title: "用途",
      key: "usage",
      render: (_, config) => (
        <div>
          <div className="config-provider">
            {config.provider}
          </div>
          <span className="muted-text">{config.model_name}</span>
        </div>
      ),
    },
    {
      title: "API Key",
      dataIndex: "api_key_masked",
      render: (value: string) => <code className="key-mask">{value}</code>,
    },
    {
      title: "接口地址",
      dataIndex: "base_url",
      width: 220,
      render: (value: string | null) => (
        <Tooltip title={value ?? "使用 Adapter 默认地址"}>
          <span className="base-url-text">{value ?? "Adapter 默认地址"}</span>
        </Tooltip>
      ),
    },
    {
      title: "最近测试",
      key: "last_test",
      width: 150,
      render: (_, config) => (
        <div className="test-result-cell">
          {statusTag(config.last_test_status)}
          <span className="muted-text">
            {config.last_tested_at
              ? dayjs(config.last_tested_at).format("MM-DD HH:mm")
              : "尚未测试"}
          </span>
        </div>
      ),
    },
    {
      title: (
        <Tooltip title="每个模型类型只能启用一个配置，启用后用于新任务">
          <span>
            启用 <InfoCircleOutlined />
          </span>
        </Tooltip>
      ),
      dataIndex: "enabled",
      width: 80,
      render: (value: boolean, config) => (
        <Tooltip
          title={
            value
              ? "关闭后该类型暂时没有活动配置"
              : config.last_test_status === "SUCCEEDED"
                ? "启用后会自动停用同类型的其他配置"
                : "请先测试成功，再启用该配置"
          }
        >
          <span className="inline-control">
            <Switch
              size="small"
              checked={value}
              loading={enablingId === config.id}
              disabled={!value && config.last_test_status !== "SUCCEEDED"}
              onChange={(enabled) => onEnabledChange(config, enabled)}
              aria-label={`切换 ${config.provider} ${config.model_name} 的启用状态`}
            />
          </span>
        </Tooltip>
      ),
    },
    {
      title: "操作",
      key: "actions",
      width: 200,
      render: (_, config) => (
        <Space size={4}>
          <Button
            size="small"
            icon={<ThunderboltOutlined />}
            loading={testingId === config.id}
            onClick={() => onTest(config)}
          >
            测试
          </Button>
          <Button size="small" icon={<EditOutlined />} onClick={() => onEdit(config)}>
            修改
          </Button>
          <Tooltip title="删除配置">
            <Button
              size="small"
              danger
              icon={<DeleteOutlined />}
              onClick={() => onDelete(config)}
              aria-label="删除配置"
            />
          </Tooltip>
        </Space>
      ),
    },
  ];
  return (
    <Table
      rowKey="id"
      columns={columns}
      dataSource={configs}
      pagination={false}
      size="middle"
      scroll={{ x: 1120 }}
    />
  );
};
