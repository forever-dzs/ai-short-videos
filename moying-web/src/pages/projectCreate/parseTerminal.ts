import type { JobStatus } from "@/interface/enums";

export type ParseTerminalAction = "succeeded" | "cancelled" | "failed";

export const parseTerminalAction = (
  status: JobStatus,
): ParseTerminalAction => {
  if (status === "SUCCEEDED") return "succeeded";
  if (status === "CANCELLED") return "cancelled";
  return "failed";
};
