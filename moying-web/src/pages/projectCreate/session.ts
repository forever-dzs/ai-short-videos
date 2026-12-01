export type ProjectCreatePhase =
  | "idle"
  | "parsing"
  | "starting_script"
  | "generating";

export interface ProjectCreateSession {
  version: 1;
  phase: ProjectCreatePhase;
  projectId: string | null;
  novelId: string | null;
  parseJobId: string | null;
  scriptJobId: string | null;
  parseKey: string | null;
  scriptKey: string | null;
  episodeCount: number;
}

const SESSION_KEY = "moying:project-create-session";

export const readProjectCreateSession = (): ProjectCreateSession | null => {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<ProjectCreateSession>;
    if (parsed.version !== 1 || !parsed.phase) return null;
    return {
      version: 1,
      phase: parsed.phase,
      projectId: parsed.projectId ?? null,
      novelId: parsed.novelId ?? null,
      parseJobId: parsed.parseJobId ?? null,
      scriptJobId: parsed.scriptJobId ?? null,
      parseKey: parsed.parseKey ?? null,
      scriptKey: parsed.scriptKey ?? null,
      episodeCount:
        typeof parsed.episodeCount === "number" ? parsed.episodeCount : 5,
    };
  } catch {
    return null;
  }
};

export const writeProjectCreateSession = (
  session: Omit<ProjectCreateSession, "version">,
): void => {
  try {
    window.sessionStorage.setItem(
      SESSION_KEY,
      JSON.stringify({ version: 1, ...session }),
    );
  } catch {
    // The in-memory flow remains usable when session storage is unavailable.
  }
};

export const clearProjectCreateSession = (): void => {
  try {
    window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // Nothing else is required when session storage is unavailable.
  }
};
