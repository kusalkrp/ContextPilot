/**
 * HttpQueue — replaces RedisQueue.
 *
 * Events are batched in-memory for 500ms then flushed to POST /event/ingest
 * on the local FastAPI backend. No Redis, no ioredis, no external dependencies.
 *
 * Design:
 * - enqueue() is synchronous and returns immediately (< 0.1ms)
 * - Flush is fire-and-forget; errors are swallowed silently
 * - If the backend is down, events are dropped (acceptable — BackendManager
 *   keeps it alive; the 500ms batch window absorbs brief restarts)
 * - Buffer capped at 500 events to bound memory use
 */

export interface CaptureEvent {
  id: string;
  timestamp: number;
  source: "vscode" | "browser";
  event_type:
    | "file_open"
    | "file_edit"
    | "terminal_command"
    | "terminal_output"
    | "git_branch"
    | "debug_start"
    | "ai_chat_open";
  filepath?: string;
  git_branch?: string;
  session_id: string;
  project_id: string;
  content: string;
}

const FLUSH_INTERVAL_MS = 500;   // batch window
const MAX_BUFFER_SIZE = 500;     // drop oldest if we exceed this

export class HttpQueue {
  private buffer: CaptureEvent[] = [];
  private flushTimer: ReturnType<typeof setTimeout> | null = null;
  private agentUrl: string;
  private sessionId: string;
  private projectId: string;

  constructor(agentUrl: string, sessionId: string, projectId: string) {
    this.agentUrl = agentUrl;
    this.sessionId = sessionId;
    this.projectId = projectId;
  }

  /**
   * Enqueue an event. Synchronous — completes in < 0.1ms.
   * Schedules a flush if one is not already pending.
   */
  enqueue(
    partial: Omit<CaptureEvent, "id" | "timestamp" | "session_id" | "project_id">
  ): void {
    // Enforce buffer cap — drop oldest event to make room
    if (this.buffer.length >= MAX_BUFFER_SIZE) {
      this.buffer.shift();
    }

    const event: CaptureEvent = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
      timestamp: Date.now(),
      session_id: this.sessionId,
      project_id: this.projectId,
      ...partial,
    };

    this.buffer.push(event);

    if (!this.flushTimer) {
      this.flushTimer = setTimeout(() => this._flush(), FLUSH_INTERVAL_MS);
    }
  }

  /** Force an immediate flush (call on extension deactivate). */
  async flushNow(): Promise<void> {
    if (this.flushTimer) {
      clearTimeout(this.flushTimer);
      this.flushTimer = null;
    }
    await this._flush();
  }

  private async _flush(): Promise<void> {
    this.flushTimer = null;
    if (this.buffer.length === 0) return;

    const events = this.buffer.splice(0, this.buffer.length);

    try {
      await fetch(`${this.agentUrl}/event/ingest`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ events }),
        signal: AbortSignal.timeout(5_000),
      });
    } catch {
      // Backend temporarily down — events dropped. BackendManager will restart it.
    }
  }
}

// Re-export old name for callers that haven't been updated yet
export { HttpQueue as RedisQueue };
