import type { JobEvent } from "@/interface/job";

export type JobEventListener = (event: JobEvent) => void;
export type SseConnectionState = "stopped" | "connecting" | "connected" | "fallback";
