import type { JobEvent } from "@/interface/job";
import { getJobEvents } from "@/api/job";
import { getAccessToken } from "@/http/token";
import { useAppStore } from "@/stores/appStore";
import type { JobEventListener } from "@/events/types";

const STREAM_PATH = "/api/v1/events/stream";
const MAX_SEEN_EVENTS = 300;

class EventBus {
  private controller: AbortController | null = null;
  private listeners = new Map<string, Set<JobEventListener>>();
  private globalListeners = new Set<JobEventListener>();
  private seenEvents = new Set<string>();
  private seenQueue: string[] = [];
  private lastEventId: string | null = null;
  private reconnectTimer: number | null = null;
  private retryCount = 0;
  private running = false;
  private rebuildTimer: number | null = null;

  start(): void {
    if (this.running) return;
    this.running = true;
    this.retryCount = 0;
    void this.connect();
  }

  stop(): void {
    this.running = false;
    this.controller?.abort();
    this.controller = null;
    if (this.reconnectTimer) window.clearTimeout(this.reconnectTimer);
    if (this.rebuildTimer) window.clearTimeout(this.rebuildTimer);
    this.reconnectTimer = null;
    this.rebuildTimer = null;
    useAppStore.getState().setSseState("stopped");
  }

  subscribe(jobId: string, callback: JobEventListener): () => void {
    const callbacks = this.listeners.get(jobId) ?? new Set<JobEventListener>();
    callbacks.add(callback);
    this.listeners.set(jobId, callbacks);
    return () => this.unsubscribe(jobId, callback);
  }

  unsubscribe(jobId: string, callback: JobEventListener): void {
    const callbacks = this.listeners.get(jobId);
    callbacks?.delete(callback);
    if (callbacks?.size === 0) this.listeners.delete(jobId);
  }

  subscribeAll(callback: JobEventListener): () => void {
    this.globalListeners.add(callback);
    return () => this.globalListeners.delete(callback);
  }

  getConnectionState() {
    return useAppStore.getState().sse_state;
  }

  getLastEventId(): string | null {
    return this.lastEventId;
  }

  private async connect(): Promise<void> {
    if (!this.running) return;
    if (this.lastEventId) {
      try {
        await this.compensate();
      } catch (error) {
        const code =
          typeof error === "object" && error !== null && "code" in error
            ? String(error.code)
            : "";
        if (code === "EVENT_CURSOR_EXPIRED") {
          this.resetCursor();
          window.dispatchEvent(new Event("moying:event-cursor-expired"));
        }
      }
    }
    this.controller?.abort();
    const controller = new AbortController();
    this.controller = controller;
    useAppStore.getState().setSseState("connecting");

    try {
      const token = getAccessToken();
      const response = await fetch(STREAM_PATH, {
        headers: {
          Accept: "text/event-stream",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...(this.lastEventId ? { "Last-Event-ID": this.lastEventId } : {}),
        },
        signal: controller.signal,
      });
      if (!response.ok || !response.body) throw new Error("SSE unavailable");
      useAppStore.getState().setSseState("connected");
      this.retryCount = 0;
      this.scheduleRebuild();
      await this.readStream(response.body);
      if (this.running) this.scheduleReconnect();
    } catch (error) {
      if (!this.running || (error instanceof DOMException && error.name === "AbortError")) {
        return;
      }
      useAppStore.getState().setSseState("fallback");
      this.scheduleReconnect();
    }
  }

  private async compensate(): Promise<void> {
    if (!this.lastEventId) return;
    const result = await getJobEvents(this.lastEventId);
    result.items.forEach((event) => {
      if (this.seenEvents.has(event.id)) return;
      this.lastEventId = event.id;
      this.remember(event.id);
      this.dispatch(event);
    });
    if (result.next_after_id) this.lastEventId = result.next_after_id;
  }

  private async readStream(body: ReadableStream<Uint8Array>): Promise<void> {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (this.running) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";
      blocks.forEach((block) => this.parseBlock(block));
    }
  }

  private parseBlock(block: string): void {
    let id: string | null = null;
    let eventName = "message";
    const dataLines: string[] = [];
    block.split("\n").forEach((line) => {
      if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    });
    if (!id || !dataLines.length || this.seenEvents.has(id)) return;
    try {
      const data = JSON.parse(dataLines.join("\n")) as JobEvent["data"];
      this.lastEventId = id;
      this.remember(id);
      this.dispatch({ id, event: eventName, data });
    } catch {
      // Malformed events are ignored; the next REST snapshot remains authoritative.
    }
  }

  private dispatch(event: JobEvent): void {
    this.globalListeners.forEach((listener) => listener(event));
    const jobId = event.data.job_id;
    if (!jobId) return;
    this.listeners.get(jobId)?.forEach((listener) => listener(event));
  }

  private remember(id: string): void {
    this.seenEvents.add(id);
    this.seenQueue.push(id);
    if (this.seenQueue.length > MAX_SEEN_EVENTS) {
      const oldest = this.seenQueue.shift();
      if (oldest) this.seenEvents.delete(oldest);
    }
  }

  private resetCursor(): void {
    this.lastEventId = null;
    this.seenEvents.clear();
    this.seenQueue = [];
  }

  private scheduleReconnect(): void {
    if (!this.running || this.reconnectTimer) return;
    this.retryCount += 1;
    const delay = Math.min(30000, 1000 * 2 ** Math.min(this.retryCount, 5));
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      void this.connect();
    }, delay);
  }

  private scheduleRebuild(): void {
    if (this.rebuildTimer) window.clearTimeout(this.rebuildTimer);
    this.rebuildTimer = window.setTimeout(() => {
      this.rebuildTimer = null;
      if (this.running) void this.connect();
    }, 28 * 60 * 1000);
  }
}

export const eventBus = new EventBus();
