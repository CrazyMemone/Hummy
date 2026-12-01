import type { AgentState, StepStatus } from "@/lib/types";

export function toNumber(value: number | string | null | undefined, fallback = 0): number {
  if (value === null || value === undefined || value === "") return fallback;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function formatClock(totalSeconds: number | null | undefined): string {
  const seconds = Math.max(0, Math.floor(totalSeconds ?? 0));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  return [hours, minutes, secs].map((part) => String(part).padStart(2, "0")).join(":");
}

export function formatDuration(totalSeconds: number | null | undefined): string {
  const seconds = Math.max(0, Math.floor(totalSeconds ?? 0));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  if (hours > 0) return `${hours}h ${String(minutes).padStart(2, "0")}m`;
  if (minutes > 0) return `${minutes} min ${String(secs).padStart(2, "0")}s`;
  return `${secs}s`;
}

export function formatCompactDuration(totalSeconds: number | null | undefined): string {
  const seconds = Math.max(0, Math.floor(totalSeconds ?? 0));
  if (seconds >= 3600) {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.round((seconds % 3600) / 60);
    return minutes ? `${hours}h ${minutes}m` : `${hours}h`;
  }
  if (seconds >= 60) {
    const minutes = Math.round(seconds / 60);
    return `${minutes} min`;
  }
  return `${seconds}s`;
}

export function formatSignedDuration(deltaSeconds: number): string {
  const sign = deltaSeconds > 0 ? "+" : deltaSeconds < 0 ? "−" : "±";
  return `${sign}${formatCompactDuration(Math.abs(deltaSeconds))}`;
}

export function formatGrams(value: number | string | null | undefined): string {
  const grams = toNumber(value);
  if (grams >= 1000) {
    return `${(grams / 1000).toLocaleString("it-IT", {
      maximumFractionDigits: 1,
      minimumFractionDigits: 0,
    })} kg`;
  }
  return `${grams.toLocaleString("it-IT", { maximumFractionDigits: 1 })} g`;
}

export function formatNumber(value: number | string | null | undefined, digits = 0): string {
  return toNumber(value).toLocaleString("it-IT", {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  });
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  try {
    return new Intl.DateTimeFormat("it-IT", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(new Date(value));
  } catch {
    return "—";
  }
}

export function formatRelativeTime(value: string | null | undefined): string {
  if (!value) return "—";
  const diff = Math.max(0, Date.now() - new Date(value).getTime()) / 1000;
  if (diff < 20) return "ora";
  if (diff < 60) return `${Math.floor(diff)}s fa`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m fa`;
  return `${Math.floor(diff / 3600)}h fa`;
}

export const SUBSTEP_STATUS_LABEL: Record<string, string> = {
  pending: "Da fare",
  running: "In corso",
  paused: "In pausa",
  completed: "Fatto",
  skipped: "Saltato",
};

export const STEP_STATUS_LABEL: Record<StepStatus, string> = {
  pending: "In attesa",
  current: "In corso",
  completed: "Completato",
  skipped: "Saltato",
  error: "Errore",
};

export const AGENT_STATUS_LABEL: Record<AgentState, string> = {
  idle: "Pronto",
  listening: "In ascolto",
  transcribing: "Trascrizione",
  thinking: "Sto pensando",
  executing: "Esecuzione tool",
  responding: "Rispondo",
  error: "Errore",
};

export const AGENT_STATUS_DETAIL: Record<AgentState, string> = {
  idle: "Pedale o testo, quando vuoi.",
  listening: "Parla ora: rilascia per inviare.",
  transcribing: "Sto convertendo la voce in comando.",
  thinking: "Recupero il contesto della ricetta.",
  executing: "Sto aggiornando il database e la timeline.",
  responding: "Preparo la risposta.",
  error: "Qualcosa non ha funzionato.",
};

export function stepDelta(actual: number | null, target: number | null): number | null {
  if (actual === null || target === null) return null;
  return actual - target;
}

export const TOOL_LABELS: Record<string, string> = {
  search_recipe_knowledge: "RAG ricetta",
  get_recipe_info: "Dati ricetta",
  get_execution_state: "Stato esecuzione",
  get_optimized_plan: "Piano sous-chef",
  start_step_timer: "Avvio substep",
  stop_step_timer: "Stop substep",
  complete_step: "Step completato",
  set_current_step: "Cambio step",
  save_recipe_version: "Nuova versione",
  update_recipe_average_times: "Medie tempi",
  sync_execution_to_google_sheets: "Sync Sheets",
};

export function toolLabel(name: string): string {
  return TOOL_LABELS[name] || name.replaceAll("_", " ");
}
