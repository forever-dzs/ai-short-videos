import type { EpisodeVersion } from "@/interface/episode";

export const selectCurrentEpisodeVersion = (
  versions: EpisodeVersion[] | undefined,
  currentVersion: number | undefined,
): EpisodeVersion | undefined =>
  versions?.find((version) => version.version === currentVersion);
