import type {
  BootstrapResponse,
  CommandResponse,
  ExecutionBundle,
  ResetResponse,
  SyncResponse,
  TimerResponse,
} from "@/lib/types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export const WS_BASE =
  process.env.NEXT_PUBLIC_WS_URL?.replace(/\/$/, "") ||
  API_BASE.replace(/^http/, "ws");

export class ApiError extends Error {
  status: number;
  detail?: string;

  constructor(message: string, status = 0, detail?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "Backend non raggiungibile. Avvia FastAPI su http://127.0.0.1:8000.",
      0,
    );
  }

  const text = await response.text();
  const payload = text ? safeJson(text) : null;
  if (!response.ok) {
    const message =
      (payload && (payload.error || payload.detail || payload.message)) ||
      `Errore ${response.status}`;
    throw new ApiError(String(message), response.status, payload?.detail);
  }
  return payload as T;
}

function safeJson(text: string): Record<string, any> | null {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export const api = {
  bootstrap: () => request<BootstrapResponse>("/api/bootstrap"),

  execution: (executionId: string) =>
    request<ExecutionBundle>(`/api/executions/${executionId}`),

  command: (executionId: string, text: string, source: "voice" | "text" | "pedal") =>
    request<CommandResponse>("/api/commands", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, text, source }),
    }),

  startTimer: (executionId: string, stepId: string) =>
    request<TimerResponse>("/api/timers/start", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId }),
    }),

  stopTimer: (executionId: string, stepId: string) =>
    request<TimerResponse>("/api/timers/stop", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId }),
    }),

  pauseTimer: (executionId: string, stepId: string) =>
    request<TimerResponse>("/api/timers/pause", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId }),
    }),

  resumeTimer: (executionId: string, stepId: string) =>
    request<TimerResponse>("/api/timers/resume", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId }),
    }),

  resetTimer: (executionId: string, stepId: string) =>
    request<TimerResponse>("/api/timers/reset", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId }),
    }),

  adjustTimer: (executionId: string, stepId: string, deltaSeconds: number) =>
    request<TimerResponse>("/api/timers/adjust", {
      method: "POST",
      body: JSON.stringify({
        execution_id: executionId,
        step_id: stepId,
        delta_seconds: deltaSeconds,
        reason: "Correzione manuale da dashboard",
      }),
    }),

  revertStep: (executionId: string) =>
    request<TimerResponse>("/api/steps/revert", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    }),

  skipStep: (executionId: string, stepId: string, reason?: string) =>
    request<TimerResponse>("/api/steps/skip", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId, reason }),
    }),

  addStepNote: (executionId: string, stepId: string, note: string) =>
    request<TimerResponse>("/api/steps/note", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, step_id: stepId, note }),
    }),

  syncSheets: (executionId: string) =>
    request<SyncResponse>("/api/sheets/sync", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    }),

  resetDemo: (executionId: string) =>
    request<ResetResponse>("/api/demo/reset", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId }),
    }),

  restartDemo: (executionId: string, newLotto?: string) =>
    request<TimerResponse>("/api/demo/restart", {
      method: "POST",
      body: JSON.stringify({ execution_id: executionId, new_lotto: newLotto || undefined }),
    }),

  health: () => request<Record<string, any>>("/api/health"),
};
