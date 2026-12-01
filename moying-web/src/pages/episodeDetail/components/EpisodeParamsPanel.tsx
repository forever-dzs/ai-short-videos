import { Alert, InputNumber, Segmented } from "antd";
import type { DurationStrategy } from "@/interface/enums";

interface EpisodeParamsPanelProps {
  targetDuration: number;
  shotDuration: number;
  strategy: DurationStrategy;
  locked: boolean;
  onTargetChange: (value: number) => void;
  onShotDurationChange: (value: number) => void;
  onStrategyChange: (value: DurationStrategy) => void;
}

export const EpisodeParamsPanel = ({
  targetDuration,
  shotDuration,
  strategy,
  locked,
  onTargetChange,
  onShotDurationChange,
  onStrategyChange,
}: EpisodeParamsPanelProps) => (
  <div className="params-panel">
    <div className="field-row">
      <label htmlFor="episode-target-duration">整集目标时长</label>
      <InputNumber
        id="episode-target-duration"
        min={30}
        max={300}
        value={targetDuration}
        disabled={locked}
        onChange={(value) => onTargetChange(value ?? 90)}
        suffix="秒"
      />
    </div>
    <div className="field-row">
      <label htmlFor="episode-shot-duration">单镜头参考时长</label>
      <InputNumber
        id="episode-shot-duration"
        min={3}
        max={30}
        value={shotDuration}
        disabled={locked}
        onChange={(value) => onShotDurationChange(value ?? 15)}
        suffix="秒"
      />
    </div>
    <div className="field-block">
      <label>时长策略</label>
      <Segmented
        block
        value={strategy}
        disabled={locked}
        options={[
          { value: "AI_ADAPTIVE", label: "AI 自适应" },
          { value: "FIXED", label: "固定时长" },
        ]}
        onChange={(value) => onStrategyChange(value as DurationStrategy)}
      />
    </div>
    <Alert
      className="duration-strategy-alert"
      type="info"
      showIcon
      message={
        strategy === "AI_ADAPTIVE"
          ? "按剧情节奏分配镜头时长"
          : "尽量贴近单镜头参考时长"
      }
      description="参数会冻结进分镜 Job 快照。"
    />
  </div>
);
