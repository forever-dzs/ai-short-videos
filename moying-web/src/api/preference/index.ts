import { get, request } from "@/http";
import type {
  UserPreferenceUpdatePayload,
  UserPreferences,
} from "@/interface/preference";

export const getPreferences = (): Promise<UserPreferences> =>
  get<UserPreferences>("/preferences");

export const updatePreferences = (
  payload: UserPreferenceUpdatePayload,
): Promise<UserPreferences> =>
  request<UserPreferences>({ method: "PUT", url: "/preferences", data: payload });
