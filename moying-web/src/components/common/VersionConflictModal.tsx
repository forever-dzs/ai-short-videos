import { Alert, Button, Modal } from "antd";
import { MarkdownViewer } from "@/components/markdown";

export interface VersionConflictState {
  draft: string;
  latest: string;
  latestVersion: number;
}

interface VersionConflictModalProps {
  conflict: VersionConflictState | null;
  loading: boolean;
  onCancel: () => void;
  onConfirm: () => void;
  onUseLatest: () => void;
}

export const VersionConflictModal = ({
  conflict,
  loading,
  onCancel,
  onConfirm,
  onUseLatest,
}: VersionConflictModalProps) => (
  <Modal
    title={`发现版本冲突 · 服务端 v${conflict?.latestVersion ?? "--"}`}
    open={Boolean(conflict)}
    width={1040}
    okText="使用服务端版本号提交我的草稿"
    cancelText="暂不覆盖"
    confirmLoading={loading}
    onOk={onConfirm}
    onCancel={onCancel}
    footer={[
      <Button key="cancel" onClick={onCancel}>
        暂不覆盖
      </Button>,
      <Button key="latest" onClick={onUseLatest}>
        采用服务端版本
      </Button>,
      <Button key="draft" type="primary" loading={loading} onClick={onConfirm}>
        用我的草稿提交
      </Button>,
    ]}
  >
    <Alert
      type="warning"
      showIcon
      message="草稿已保留，不会静默覆盖服务端内容"
      description="确认后才会使用服务端最新版本号重新提交当前草稿。"
      className="conflict-alert"
    />
    <div className="conflict-grid">
      <div className="conflict-pane">
        <div className="conflict-pane-head">我的草稿</div>
        <MarkdownViewer content={conflict?.draft ?? ""} />
      </div>
      <div className="conflict-pane">
        <div className="conflict-pane-head">服务端最新版本</div>
        <MarkdownViewer content={conflict?.latest ?? ""} />
      </div>
    </div>
  </Modal>
);
