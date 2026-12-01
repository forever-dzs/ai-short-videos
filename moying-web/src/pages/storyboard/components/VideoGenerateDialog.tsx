import { Alert, Modal } from "antd";
import { useEffect, useState } from "react";
import type { AspectRatio } from "@/interface/enums";
import type { ShotDetail } from "@/interface/shot";
import { formatDuration } from "@/utils/format";

interface VideoGenerateDialogProps {
  detail: ShotDetail | null;
  open: boolean;
  loading: boolean;
  defaultAspectRatio: AspectRatio;
  hasVideoModel: boolean;
  modelName: string | null;
  onClose: () => void;
  onSubmit: (aspectRatio: AspectRatio) => void;
}

const ratios: Array<{ value: AspectRatio; label: string; shape: string }> = [
  { value: "9:16", label: "9:16 竖屏", shape: "portrait" },
  { value: "16:9", label: "16:9 横屏", shape: "landscape" },
  { value: "1:1", label: "1:1 方形", shape: "square" },
];

export const VideoGenerateDialog = ({
  detail,
  open,
  loading,
  defaultAspectRatio,
  hasVideoModel,
  modelName,
  onClose,
  onSubmit,
}: VideoGenerateDialogProps) => {
  const [ratio, setRatio] = useState<AspectRatio>(defaultAspectRatio);
  const referenceCount =
    detail?.shot.assets.filter(
      (asset) =>
        asset.reference_status === "ACTIVE" && asset.prompt_reference_enabled,
    ).length ?? 0;

  useEffect(() => {
    if (open) setRatio(defaultAspectRatio);
  }, [defaultAspectRatio, open]);

  const canSubmit = Boolean(detail && hasVideoModel);

  return (
    <Modal
      className="video-generate-dialog"
      title="生成单镜头视频片段"
      open={open}
      width={650}
      okText="创建视频任务"
      cancelText="取消"
      confirmLoading={loading}
      okButtonProps={{ disabled: !canSubmit }}
      onOk={() => {
        if (canSubmit) onSubmit(ratio);
      }}
      onCancel={onClose}
      destroyOnHidden
    >
      {detail && (
        <div className="dialog-stack">
          {!hasVideoModel && (
            <Alert
              type="warning"
              showIcon
              message="暂无已启用的视频模型"
              description="请先在设置中测试并启用一个视频模型。"
            />
          )}
          <div className="ratio-options">
            {ratios.map((item) => (
              <button
                type="button"
                key={item.value}
                className={`ratio-option ${ratio === item.value ? "is-active" : ""}`}
                onClick={() => setRatio(item.value)}
              >
                <span className={`ratio-shape ${item.shape}`} />
                <span>{item.label}</span>
              </button>
            ))}
          </div>
          <div className="video-dialog-info">
            <span>视频模型</span>
            <strong>{modelName ?? "未启用"}</strong>
            <span>生成范围</span>
            <strong>仅当前镜头</strong>
            <span>镜头编号</span>
            <strong>SHOT {String(detail.shot.shot_no).padStart(2, "0")}</strong>
            <span>镜头实际时长</span>
            <strong>{formatDuration(detail.version.duration_sec)}</strong>
            <span>参考图</span>
            <strong>{referenceCount} 张</strong>
          </div>
          {referenceCount === 0 ? (
            <Alert
              type="info"
              showIcon
              message="仅使用提示词生成"
              description="当前镜头没有勾选资产参考图，将按文本生成视频。"
            />
          ) : (
            <Alert
              type="success"
              showIcon
              message={`使用 ${referenceCount} 张资产参考图`}
              description="参考图来自编辑提示词中勾选的资产，请求字段由当前模型协议决定。"
            />
          )}
        </div>
      )}
    </Modal>
  );
};
