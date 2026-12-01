import { getEpisodeVersions } from "@/api/episode";
import type { VersionConflictState } from "@/components/common";
import { isApiError } from "@/utils/errorCode";

export const resolveEpisodeConflict = async (
  episodeId: string,
  draft: string,
  error: unknown,
  fallbackVersion: number,
): Promise<VersionConflictState | null> => {
  if (!isApiError(error) || error.code !== "VERSION_CONFLICT") return null;
  const details = error.details as { current_version?: unknown } | undefined;
  const latestVersion =
    typeof details?.current_version === "number"
      ? details.current_version
      : fallbackVersion;
  try {
    const versions = await getEpisodeVersions(episodeId);
    const currentVersion = versions.find(
      (version) => version.version === latestVersion,
    );
    return {
      draft,
      latest: currentVersion?.content_markdown ?? "服务端当前版本内容暂不可读取",
      latestVersion,
    };
  } catch {
    return {
      draft,
      latest: "服务端最新内容暂不可读取",
      latestVersion,
    };
  }
};
