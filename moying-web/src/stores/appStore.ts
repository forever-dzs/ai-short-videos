import { create } from "zustand";

export type SseConnectionState = "stopped" | "connecting" | "connected" | "fallback";

export interface GenerationPreferences {
  aspect_ratio: "9:16" | "16:9" | "1:1";
  episode_count: number;
  target_duration_sec: number;
  default_shot_duration_sec: number;
  duration_strategy: "AI_ADAPTIVE" | "FIXED";
  script_revision_limit: number;
  episode_split_revision_limit: number;
  storyboard_revision_limit: number;
  analysis_depth: "FAST" | "STANDARD" | "DEEP";
  analysis_max_chunks: number;
  transient_retry_limit: number;
  retry_backoff_seconds: number;
  video_segment_strategy: "AUTO" | "PREFER_5S" | "PREFER_10S";
  asset_image_profile: "STANDARD" | "THREE_VIEW" | "SINGLE_VIEW";
}

interface AppState {
  sider_collapsed: boolean;
  sse_state: SseConnectionState;
  generation_preferences: GenerationPreferences;
  setSiderCollapsed: (collapsed: boolean) => void;
  setSseState: (state: SseConnectionState) => void;
  setGenerationPreferences: (preferences: GenerationPreferences) => void;
}

export const useAppStore = create<AppState>((set) => ({
  sider_collapsed: false,
  sse_state: "stopped",
  generation_preferences: {
    aspect_ratio: "9:16",
    episode_count: 5,
    target_duration_sec: 90,
    default_shot_duration_sec: 15,
    duration_strategy: "AI_ADAPTIVE",
    script_revision_limit: 2,
    episode_split_revision_limit: 2,
    storyboard_revision_limit: 2,
    analysis_depth: "STANDARD",
    analysis_max_chunks: 5,
    transient_retry_limit: 1,
    retry_backoff_seconds: 15,
    video_segment_strategy: "AUTO",
    asset_image_profile: "STANDARD",
  },
  setSiderCollapsed: (sider_collapsed) => set({ sider_collapsed }),
  setSseState: (sse_state) => set({ sse_state }),
  setGenerationPreferences: (generation_preferences) =>
    set({ generation_preferences }),
}));
