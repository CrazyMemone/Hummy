"use client";

import { create } from "zustand";
import { toast } from "sonner";

import { ApiError, api } from "@/lib/api";
import type {
  AgentState,
  ChatMessage,
  CommandMeta,
  ExecutionBundle,
  RealtimeEvent,
  RuntimeCapabilities,
  ToolActivity,
  ToolTrace,
} from "@/lib/types";

type Source = "voice" | "text" | "pedal";

interface HummyState {
  bundle: ExecutionBundle | null;
  capabilities: RuntimeCapabilities | null;
  messages: ChatMessage[];
  loading: boolean;
  refreshing: boolean;
  sending: boolean;
  resetting: boolean;
  restarting: boolean;
  syncing: boolean;
  actionBusy: string | null;
  error: string | null;
  agentState: AgentState;
  agentDetail: string | null;
  toolActivity: ToolActivity | null;
  wsConnected: boolean;
  clockOffset: number;
  lastTranscript: string;
  voiceOutput: boolean;

  init: () => Promise<void>;
  refresh: () => Promise<void>;
  sendCommand: (text: string, source?: Source) => Promise<void>;
  startTimer: (stepId: string, substepId?: string | null) => Promise<void>;
  stopTimer: (stepId: string, substepId?: string | null) => Promise<void>;
  pauseTimer: (stepId: string, substepId?: string | null) => Promise<void>;
  resumeTimer: (stepId: string, substepId?: string | null) => Promise<void>;
  resetTimer: (stepId: string, substepId?: string | null) => Promise<void>;
  adjustTimer: (stepId: string, deltaSeconds: number, substepId?: string | null) => Promise<void>;
  skipStep: (stepId: string) => Promise<void>;
  revertStep: () => Promise<void>;
  syncSheets: () => Promise<void>;
  resetDemo: () => Promise<void>;
  restartExecution: (newLotto?: string) => Promise<void>;
  handleRealtime: (event: RealtimeEvent) => void;
  ingestMessage: (message: ChatMessage) => void;
  setTranscript: (text: string) => void;
  setAgentState: (state: AgentState, detail?: string | null) => void;
  setVoiceOutput: (enabled: boolean) => void;
  setWsConnected: (connected: boolean) => void;
  clearError: () => void;
}

let initPromise: Promise<void> | null = null;
let refreshInFlight: Promise<void> | null = null;
let refreshDebounce: ReturnType<typeof setTimeout> | null = null;

function timestamp(message: ChatMessage): number {
  return new Date(message.created_at).getTime();
}

function mergeMessages(existing: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const map = new Map<string, ChatMessage>();
  for (const message of existing) map.set(message.id, message);
  for (const message of incoming) {
    const local = map.get(message.id);
    map.set(
      message.id,
      local
        ? {
            ...message,
            tool_trace: message.tool_trace ?? local.tool_trace,
            meta: message.meta ?? local.meta,
          }
        : message,
    );
  }
  return [...map.values()].sort((a, b) => timestamp(a) - timestamp(b));
}

function computeClockOffset(bundle: ExecutionBundle): number {
  return new Date(bundle.server_time).getTime() - Date.now();
}

function scheduleRefresh(get: () => HummyState) {
  if (refreshDebounce) clearTimeout(refreshDebounce);
  refreshDebounce = setTimeout(() => {
    refreshDebounce = null;
    void get().refresh();
  }, 220);
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "Errore inatteso";
}

export const useHummyStore = create<HummyState>((set, get) => ({
  bundle: null,
  capabilities: null,
  messages: [],
  loading: true,
  refreshing: false,
  sending: false,
  resetting: false,
  restarting: false,
  syncing: false,
  actionBusy: null,
  error: null,
  agentState: "idle",
  agentDetail: null,
  toolActivity: null,
  wsConnected: false,
  clockOffset: 0,
  lastTranscript: "",
  voiceOutput: false,

  init: async () => {
    if (initPromise) return initPromise;
    set({ loading: true, error: null });
    initPromise = (async () => {
      try {
        const { bundle, capabilities } = await api.bootstrap();
        set({
          bundle,
          capabilities: capabilities ?? null,
          messages: mergeMessages([], bundle.messages),
          loading: false,
          error: null,
          clockOffset: computeClockOffset(bundle),
          agentState: (bundle.execution.agent_state as AgentState) || "idle",
        });
      } catch (error) {
        set({ loading: false, error: errorMessage(error) });
      } finally {
        initPromise = null;
      }
    })();
    return initPromise;
  },

  refresh: async () => {
    const executionId = get().bundle?.execution.id;
    if (!executionId) return;
    if (refreshInFlight) return refreshInFlight;
    set({ refreshing: true });
    refreshInFlight = (async () => {
      try {
        const bundle = await api.execution(executionId);
        const state = get();
        const localActive = ["listening", "transcribing", "thinking", "executing", "responding"].includes(
          state.agentState,
        );
        set({
          bundle,
          messages: mergeMessages(state.messages, bundle.messages),
          clockOffset: computeClockOffset(bundle),
          agentState:
            localActive && state.sending
              ? state.agentState
              : ((bundle.execution.agent_state as AgentState) || "idle"),
          refreshing: false,
        });
      } catch (error) {
        set({ refreshing: false });
        // Polling failures are non-fatal; surface only when the demo is offline.
        if (!get().bundle) set({ error: errorMessage(error) });
      } finally {
        refreshInFlight = null;
      }
    })();
    return refreshInFlight;
  },

  sendCommand: async (rawText, source = "text") => {
    const text = rawText.trim();
    const executionId = get().bundle?.execution.id;
    if (!text || !executionId || get().sending) return;

    const tempId = `temp-${Date.now()}`;
    const optimistic: ChatMessage = {
      id: tempId,
      execution_id: executionId,
      role: "user",
      content: text,
      tool_used: null,
      created_at: new Date().toISOString(),
    };

    set((state) => ({
      sending: true,
      agentState: "thinking",
      agentDetail: null,
      toolActivity: null,
      lastTranscript: source === "voice" ? text : state.lastTranscript,
      messages: [...state.messages, optimistic],
    }));

    try {
      const response = await api.command(executionId, text, source);
      const currentBundle = get().bundle;
      const bundle = response.bundle ?? currentBundle;
      if (!bundle) throw new Error("Bundle mancante nella risposta");

      const incoming = [...(bundle.messages ?? [])];
      if (response.user_message) incoming.push(response.user_message);
      if (response.message) {
        incoming.push({
          ...response.message,
          tool_trace: response.tool_trace as ToolTrace[],
          meta: response.meta as CommandMeta,
        });
      }

      set((state) => {
        const withoutTemp = state.messages.filter((message) => message.id !== tempId);
        return {
          bundle,
          messages: mergeMessages(withoutTemp, incoming),
          sending: false,
          agentState: "idle",
          agentDetail: null,
          clockOffset: response.bundle
            ? computeClockOffset(response.bundle)
            : state.clockOffset,
          toolActivity: null,
        };
      });

      if (response.meta?.fallback_reason) {
        toast.warning("Risposta in modalità fallback", {
          description: "Il modello non ha risposto: l'azione è stata gestita dal router deterministico.",
        });
      }
    } catch (error) {
      const message = errorMessage(error);
      set((state) => ({
        sending: false,
        agentState: "error",
        messages: [
          ...state.messages,
          {
            id: `error-${Date.now()}`,
            execution_id: executionId,
            role: "system",
            content: `Comando non inviato: ${message}`,
            tool_used: null,
            created_at: new Date().toISOString(),
          },
        ],
      }));
      toast.error("Comando non inviato", { description: message });
      setTimeout(() => {
        if (get().agentState === "error") set({ agentState: "idle" });
      }, 4000);
    }
  },

  startTimer: async (stepId, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.startTimer(executionId, stepId, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Substep avviato", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Timer non avviato", { description: errorMessage(error) });
    }
  },

  stopTimer: async (stepId, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.stopTimer(executionId, stepId, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
        agentState: "idle",
      }));
      toast.success(response.step_completed === false ? "Substep completato" : "Step completato", {
        description: response.message,
      });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Timer non fermato", { description: errorMessage(error) });
    }
  },

  pauseTimer: async (stepId, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.pauseTimer(executionId, stepId, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Timer in pausa", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Pausa non riuscita", { description: errorMessage(error) });
    }
  },

  resumeTimer: async (stepId, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.resumeTimer(executionId, stepId, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Timer ripreso", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Ripresa non riuscita", { description: errorMessage(error) });
    }
  },

  resetTimer: async (stepId, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.resetTimer(executionId, stepId, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Timer azzerato", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Reset non riuscito", { description: errorMessage(error) });
    }
  },

  adjustTimer: async (stepId, deltaSeconds, substepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.adjustTimer(executionId, stepId, deltaSeconds, substepId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Timer corretto", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Correzione non riuscita", { description: errorMessage(error) });
    }
  },

  skipStep: async (stepId) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().actionBusy) return;
    set({ actionBusy: stepId });
    try {
      const response = await api.skipStep(executionId, stepId, "Salto manuale da dashboard");
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        actionBusy: null,
      }));
      toast.success("Step saltato", { description: response.message });
    } catch (error) {
      set({ actionBusy: null });
      toast.error("Salto non riuscito", { description: errorMessage(error) });
    }
  },

  revertStep: async () => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().resetting) return;
    set({ resetting: true });
    try {
      const response = await api.revertStep(executionId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        resetting: false,
      }));
      toast.success("Step precedente ripristinato", { description: response.message });
    } catch (error) {
      set({ resetting: false });
      toast.error("Ripristino non riuscito", { description: errorMessage(error) });
    }
  },

  syncSheets: async () => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().syncing) return;
    set({ syncing: true });
    try {
      const response = await api.syncSheets(executionId);
      set((state) => ({
        bundle: response.bundle,
        messages: mergeMessages(state.messages, response.bundle.messages),
        clockOffset: computeClockOffset(response.bundle),
        syncing: false,
      }));
      toast.success("Sync completata", { description: response.message });
    } catch (error) {
      set({ syncing: false });
      toast.error("Sync non riuscita", { description: errorMessage(error) });
    }
  },

  resetDemo: async () => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().resetting) return;
    set({ resetting: true });
    try {
      const response = await api.resetDemo(executionId);
      const bundle = response.bundle;
      set({
        bundle,
        messages: mergeMessages([], bundle.messages),
        clockOffset: computeClockOffset(bundle),
        agentState: "idle",
        toolActivity: null,
        resetting: false,
        lastTranscript: "",
      });
      toast.success("Demo ripristinata", {
        description: "R04 pronta dallo step 4, con timer spenti e chat pulita.",
      });
    } catch (error) {
      set({ resetting: false });
      toast.error("Reset non riuscito", { description: errorMessage(error) });
    }
  },

  restartExecution: async (newLotto) => {
    const executionId = get().bundle?.execution.id;
    if (!executionId || get().restarting) return;
    set({ restarting: true });
    try {
      const response = await api.restartDemo(executionId, newLotto);
      const bundle = response.bundle;
      set({
        bundle,
        messages: mergeMessages(get().messages, bundle.messages),
        clockOffset: computeClockOffset(bundle),
        agentState: "idle",
        toolActivity: null,
        restarting: false,
        lastTranscript: "",
      });
      toast.success("Esecuzione riavviata", {
        description: "Tutti gli step sono pronti da capo, timer azzerati.",
      });
    } catch (error) {
      set({ restarting: false });
      toast.error("Riavvio non riuscito", { description: errorMessage(error) });
    }
  },

  handleRealtime: (event) => {
    switch (event.type) {
      case "connected":
        set({
          wsConnected: true,
          clockOffset: new Date(event.server_time).getTime() - Date.now(),
        });
        break;
      case "agent_status":
        set({
          agentState: event.status,
          agentDetail: event.detail ?? null,
          ...(event.status === "idle" ? { toolActivity: null } : {}),
        });
        break;
      case "chat_message":
        get().ingestMessage(event.message);
        break;
      case "tool_started":
        set({
          toolActivity: {
            name: event.name,
            state: "running",
            startedAt: Date.now(),
          },
        });
        break;
      case "tool_finished":
        set({
          toolActivity: {
            name: event.name,
            state: event.ok ? "done" : "failed",
            summary: event.summary,
            startedAt: Date.now(),
          },
        });
        break;
      case "sheet_sync_completed":
        set({ syncing: false });
        scheduleRefresh(get);
        break;
      case "step_updated":
      case "timer_started":
      case "timer_stopped":
      case "timer_paused":
      case "timer_resumed":
      case "timer_reset":
      case "timer_adjusted":
      case "execution_reverted":
      case "execution_restarted":
      case "step_note_added":
      case "step_target_updated":
      case "execution_completed":
      case "recipe_version_saved":
      case "averages_updated":
      case "demo_reset":
        scheduleRefresh(get);
        break;
      case "error":
        toast.error("Errore realtime", { description: event.message || event.detail });
        break;
      default:
        break;
    }
  },

  ingestMessage: (message) => {
    set((state) => {
      if (state.messages.some((item) => item.id === message.id)) {
        return {
          messages: state.messages.map((item) => (item.id === message.id ? message : item)),
        };
      }
      const optimisticIndex = state.messages.findIndex(
        (item) =>
          item.id.startsWith("temp-") &&
          item.role === message.role &&
          item.content.trim() === message.content.trim(),
      );
      if (optimisticIndex >= 0) {
        const messages = [...state.messages];
        messages[optimisticIndex] = message;
        return { messages };
      }
      return { messages: [...state.messages, message] };
    });
  },

  setTranscript: (text) => set({ lastTranscript: text }),
  setAgentState: (state, detail = null) => set({ agentState: state, agentDetail: detail }),
  setVoiceOutput: (enabled) => set({ voiceOutput: enabled }),
  setWsConnected: (connected) => set({ wsConnected: connected }),
  clearError: () => set({ error: null }),
}));
