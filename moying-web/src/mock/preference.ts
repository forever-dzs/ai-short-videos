import { http } from "msw";
import type {
  UserPreferenceUpdatePayload,
  UserPreferences,
} from "@/interface/preference";
import { delay, jsonBody, ok } from "@/mock/utils";

const preferences: UserPreferences = {
  default_aspect_ratio: "9:16",
  default_episode_count: 5,
  default_episode_duration_sec: 90,
  default_shot_duration_sec: 15,
  default_duration_strategy: "AI_ADAPTIVE",
  script_revision_limit: 2,
  episode_split_revision_limit: 2,
  storyboard_revision_limit: 2,
  analysis_depth: "STANDARD",
  analysis_max_chunks: 5,
  transient_retry_limit: 1,
  retry_backoff_seconds: 15,
  video_segment_strategy: "AUTO",
  asset_image_profile: "STANDARD",
};

export const preferenceHandlers = [
  http.get("/api/v1/preferences", async () => {
    await delay(180);
    return ok({ ...preferences });
  }),
  http.put("/api/v1/preferences", async ({ request }) => {
    await delay(220);
    const payload = await jsonBody<UserPreferenceUpdatePayload>(request);
    Object.assign(preferences, payload);
    return ok({ ...preferences });
  }),
];
