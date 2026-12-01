import { CloseOutlined, DeleteOutlined } from "@ant-design/icons";
import { Button, Space } from "antd";

interface BatchToolbarProps {
  active: boolean;
  count: number;
  deleteLabel?: string;
  loading?: boolean;
  onEnter: () => void;
  onExit: () => void;
  onDelete: () => void;
}

export const BatchToolbar = ({
  active,
  count,
  deleteLabel = "删除选中",
  loading,
  onEnter,
  onExit,
  onDelete,
}: BatchToolbarProps) => (
  <Space>
    {active ? (
      <>
        <Button icon={<CloseOutlined />} onClick={onExit} disabled={loading}>
          取消
        </Button>
        <Button
          danger
          type="primary"
          icon={<DeleteOutlined />}
          disabled={count === 0 || loading}
          loading={loading}
          onClick={onDelete}
        >
          {count > 0 ? `${deleteLabel}（${count}）` : deleteLabel}
        </Button>
      </>
    ) : (
      <Button danger onClick={onEnter}>
        批量删除
      </Button>
    )}
  </Space>
);
