import { Alert, List, Modal, Tag } from "antd";
import type { BatchDeleteResult, DeleteResult } from "@/interface/common";

interface BatchDeleteResultModalProps {
  result: BatchDeleteResult | null;
  open: boolean;
  onClose: () => void;
}

export const BatchDeleteResultModal = ({
  result,
  open,
  onClose,
}: BatchDeleteResultModalProps) => {
  const pendingReasonText = (item: DeleteResult): string => {
    if (item.pending_reason === "WAITING_JOB_CANCELLATION") return "等待关联任务取消";
    if (item.pending_reason === "WAITING_PROVIDER_CANCELLATION") {
      return "等待供应商任务取消";
    }
    if (item.pending_reason === "WAITING_MEDIA_REFERENCE_SCAN") {
      return "等待媒体引用扫描";
    }
    return "等待服务端处理";
  };

  return (
    <Modal
      title="批量删除结果"
      open={open}
      onCancel={onClose}
      onOk={onClose}
      okText="知道了"
      cancelButtonProps={{ style: { display: "none" } }}
    >
      {result && (
        <div className="batch-result-stack">
          <Alert
            type={result.summary.pending_count + result.summary.rejected_count === 0 ? "success" : "warning"}
            showIcon
            message={`共 ${result.summary.total_count} 项：删除 ${result.summary.deleted_count}，拒绝 ${result.summary.rejected_count}，待处理 ${result.summary.pending_count}`}
            description="软删除不等于物理删除，物理文件与历史引用由服务端策略处理。"
          />
          <List
            size="small"
            dataSource={result.items}
            renderItem={(item) => (
              <List.Item>
                <div>
                  <div>
                    <Tag
                      color={
                        item.status === "DELETED"
                          ? "success"
                          : item.status === "REJECTED"
                            ? "error"
                            : "warning"
                      }
                    >
                      {item.status}
                    </Tag>
                    <code>{item.resource_type}</code> · <code>{item.resource_id}</code>
                  </div>
                  <span className="muted-text">
                    {item.status === "PENDING"
                      ? pendingReasonText(item)
                      : item.message}
                  </span>
                  {item.parent_resource_id && (
                    <span className="muted-text">
                      父资源：{item.parent_resource_id}
                    </span>
                  )}
                </div>
                <Tag>{item.error_code ?? item.pending_reason ?? "OK"}</Tag>
              </List.Item>
            )}
          />
        </div>
      )}
    </Modal>
  );
};
