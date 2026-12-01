import { ClockCircleOutlined } from "@ant-design/icons";
import { Alert, Checkbox, Empty, Modal, Tag } from "antd";
import { useMemo, useState } from "react";
import type { Episode } from "@/interface/episode";
import type { VideoLibraryItem } from "@/interface/video";
import {
  canToggleComposeSegment,
  composeCandidateSegments,
  segmentBatchId,
} from "@/pages/video/composeVideoSelection";
import { formatDuration } from "@/utils/format";

interface ComposeVideoDialogProps {
  episode: Episode | null;
  items: VideoLibraryItem[];
  open: boolean;
  loading: boolean;
  thumbnailFor: (item: VideoLibraryItem) => string;
  onClose: () => void;
  onConfirm: (batchId: string, segmentIds: string[]) => void;
}

export const ComposeVideoDialog = ({
  episode,
  items,
  open,
  loading,
  thumbnailFor,
  onClose,
  onConfirm,
}: ComposeVideoDialogProps) => {
  const segments = useMemo(() => composeCandidateSegments(items), [items]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const selectedSegments = segments.filter((item) =>
    selectedIds.includes(item.data.id),
  );
  const activeBatchId = segmentBatchId(selectedSegments);
  const selectedBatchCount = new Set(
    selectedSegments.map((item) => item.data.generation_batch_id),
  ).size;

  const toggleSegment = (segmentId: string) => {
    const segment = segments.find((item) => item.data.id === segmentId);
    if (!segment) return;
    const selected = selectedIds.includes(segmentId);
    if (!selected && !canToggleComposeSegment(segment, selectedSegments)) return;
    setSelectedIds((current) =>
      current.includes(segmentId)
        ? current.filter((id) => id !== segmentId)
        : [...current, segmentId],
    );
  };

  const confirm = () => {
    if (!activeBatchId || selectedBatchCount !== 1) return;
    onConfirm(activeBatchId, selectedSegments.map((item) => item.data.id));
  };

  return (
    <Modal
      title={episode ? `合成视频 · EP ${String(episode.episode_no).padStart(2, "0")}` : "合成视频"}
      open={open}
      width={680}
      okText="确定"
      cancelText="取消"
      okButtonProps={{ disabled: selectedIds.length === 0 }}
      cancelButtonProps={{ disabled: loading }}
      confirmLoading={loading}
      closable={!loading}
      maskClosable={!loading}
      onOk={confirm}
      onCancel={onClose}
      destroyOnHidden
    >
      <div className="compose-video-dialog">
        {segments.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="当前剧集没有已成功生成且通过标识校验的视频片段"
          />
        ) : (
          <>
            <Alert
              type="info"
              showIcon
              message="只合成勾选的视频片段；一个合成任务只能选择一个生成批次"
            />
            <div className="compose-segment-list">
              {segments.map((item) => {
                const selected = selectedIds.includes(item.data.id);
                const disabled =
                  !selected &&
                  !canToggleComposeSegment(item, selectedSegments);
                return (
                  <label
                    className={`compose-segment-item ${selected ? "is-selected" : ""} ${disabled ? "is-disabled" : ""}`}
                    key={item.data.id}
                  >
                    <Checkbox
                      checked={selected}
                      disabled={disabled}
                      onChange={() => toggleSegment(item.data.id)}
                    />
                    <span
                      className="compose-segment-thumb"
                      style={{
                        backgroundImage: `url(${thumbnailFor(item)})`,
                      }}
                    />
                    <span className="compose-segment-copy">
                      <strong>片段 {String(item.data.segment_no).padStart(2, "0")}</strong>
                      <span>
                        <ClockCircleOutlined />
                        {formatDuration(item.data.duration_sec)}
                      </span>
                      <span>批次 {item.data.generation_batch_id.slice(0, 8)}</span>
                    </span>
                    <Tag color={disabled ? "default" : "success"}>
                      {disabled ? "其他批次" : "可合成"}
                    </Tag>
                  </label>
                );
              })}
            </div>
            <div className="compose-selection-summary">
              已选择 {selectedSegments.length} 个片段
              {activeBatchId && (
                <span> · 批次 {activeBatchId.slice(0, 8)}</span>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
};
