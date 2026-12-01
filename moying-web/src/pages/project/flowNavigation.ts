import type { Episode } from "@/interface/episode";
import type { Script } from "@/interface/script";

export const projectCreatePath = (projectId: string): string =>
  `/projects/new?projectId=${projectId}`;

export const episodeEntryPath = (
  episode: Episode,
  hasActiveStoryboardSplit = false,
): string =>
  !hasActiveStoryboardSplit && episode.shot_total > 0
    ? `/episodes/${episode.id}/storyboard`
    : `/episodes/${episode.id}`;

export const projectEntryPath = (
  projectId: string,
  latestScript: Script | undefined,
  episodes: Episode[],
  hasActiveSplit = false,
): string => {
  if (!latestScript) {
    return projectCreatePath(projectId);
  }
  if (latestScript.status !== "READY") {
    return projectCreatePath(projectId);
  }
  if (hasActiveSplit) {
    return `/projects/${projectId}/scripts/${latestScript.id}`;
  }
  if (episodes.length > 0) {
    return `/projects/${projectId}/scripts/${latestScript.id}/episodes`;
  }
  return `/projects/${projectId}/scripts/${latestScript.id}`;
};
