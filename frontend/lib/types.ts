export type AgentState =
  | "idle"
  | "listening"
  | "transcribing"
  | "thinking"
  | "executing"
  | "responding"
  | "error";

export type StepStatus = "pending" | "current" | "completed" | "skipped" | "error";

export interface Recipe {
  id: string;
  cooki_recipe_id: string | null;
  name: string;
  slug: string | null;
  description: string | null;
  default_yield_g: number | string | null;
  default_portion_g: number | string | null;
  created_at?: string;
  updated_at?: string;
}

export interface RecipeVersion {
  id: string;
  recipe_id: string;
  version_label: string;
  source: string | null;
  approval_status: string | null;
  is_active: boolean;
  created_at: string;
}

export interface Execution {
  id: string;
  recipe_id: string;
  recipe_version_id: string | null;
  lotto: string | null;
  batch_size_total: number | string | null;
  actual_yield_g: number | string | null;
  machinery_used: string | null;
  status: string;
  current_step_id: string | null;
  agent_state: AgentState | string;
  started_at: string;
  completed_at: string | null;
  frozen_at: string | null;
  shipped_at: string | null;
}

export interface SubstepTimes {
  total_seconds: number;
  human_seconds: number;
  machine_seconds: number;
}

export type SubstepStatus = "pending" | "running" | "paused" | "completed" | "skipped";

export interface Substep {
  id: string;
  position: number;
  description: string | null;
  ideal_time_seconds: number | null;
  weight_g: number | string | null;
  resource_mode: string | null;
  machinery: string | null;
  /** Tempi base (standard della ricetta). */
  base: SubstepTimes;
  /** Medie dei tempi reali (null finché non c'è almeno un campione). */
  average: (SubstepTimes & { samples: number }) | null;
  /** Stima usata dal piano: media se disponibile, altrimenti base. */
  estimate: SubstepTimes & { source: "media" | "base" };
  status: SubstepStatus;
  actual_duration_seconds: number | null;
  ended_at: string | null;
  timer: StepTimer;
}

export interface StepTimer {
  running: boolean;
  paused: boolean;
  started_at: string | null;
  paused_at: string | null;
  elapsed_seconds: number;
  base_elapsed_seconds: number;
  target_seconds: number | null;
  last_event_type: string | null;
  exists: boolean;
  active_substep_id?: string | null;
}

export interface RecipeStep {
  id: string;
  position: number;
  title: string;
  description_verbose: string | null;
  description_synthetic: string | null;
  /** Somma dei tempi totali base dei substep. */
  target_time_seconds: number | null;
  /** Somma delle stime dei substep (medie se disponibili). */
  estimated_time_seconds: number | null;
  human_time_seconds: number;
  machine_time_seconds: number;
  depends_on: number[] | null;
  active_substep_id: string | null;
  next_substep_id: string | null;
  timer_required: boolean;
  machinery: string | null;
  yield_g: number | string | null;
  status: StepStatus;
  assigned_chef: string | null;
  started_at: string | null;
  ended_at: string | null;
  actual_duration_seconds: number | null;
  notes: string | null;
  step_execution_id: string | null;
  timer: StepTimer;
  average_duration_seconds: number | string | null;
  average_sample_count: number;
  substeps: Substep[];
}

export interface Ingredient {
  id: string;
  name: string;
  quantity_g: number | string | null;
  percentage: number | string | null;
  note: string | null;
}

export interface ChatMessage {
  id: string;
  execution_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  tool_used: string | null;
  created_at: string;
  tool_trace?: ToolTrace[];
  meta?: CommandMeta;
}

export interface ToolTrace {
  name: string;
  ok: boolean;
  summary: string;
  duration_ms: number;
  args?: Record<string, unknown>;
}

export interface CommandMeta {
  engine?: string;
  model?: string | null;
  latency_ms?: number;
  llm_latency_ms?: number;
  fallback_reason?: string | null;
  source?: string;
  tools_used?: string[];
  usage?: Record<string, unknown> | null;
}

export interface ExecutionStats {
  total_steps: number;
  completed_steps: number;
  skipped_steps: number;
  remaining_steps: number;
  progress_pct: number;
  current_position: number | null;
  estimated_total_seconds: number;
  estimated_remaining_seconds: number;
  sequential_remaining_seconds?: number;
  optimized_saving_seconds?: number;
  elapsed_seconds: number;
}

export interface PlanTask {
  step_id: string;
  step_position: number;
  step_title: string;
  substep_id: string | null;
  substep_position: number | null;
  description: string;
  start_seconds: number;
  end_seconds: number;
  human_seconds: number;
  machine_seconds: number;
  total_seconds: number;
  operator: string | null;
  machinery: string[];
  state: "planned" | "running" | "paused";
  critical_path_seconds: number;
}

export interface PlanWaiting {
  waiting_on: {
    step_id: string;
    substep_id: string | null;
    label: string;
    remaining_seconds: number;
  };
  do_meanwhile: Array<{
    step_id: string;
    substep_id: string | null;
    label: string;
    start_seconds: number;
    operator: string | null;
  }>;
}

export interface ExecutionPlan {
  operators: string[];
  makespan_seconds: number;
  sequential_seconds: number;
  saving_seconds: number;
  tasks: PlanTask[];
  now: PlanTask[];
  while_waiting: PlanWaiting[];
  step_windows: Record<string, { start_seconds: number; end_seconds: number }>;
  summary: string;
  algorithm: string;
}

export interface SyncRun {
  id: string;
  status: string;
  spreadsheet_id: string | null;
  range: string | null;
  error: string | null;
  synced_at: string;
}

export interface ExecutionBundle {
  execution: Execution;
  recipe: Recipe;
  version: RecipeVersion | null;
  steps: RecipeStep[];
  ingredients: Ingredient[];
  averages: Array<{
    step_id: string;
    average_duration_seconds: number | string;
    sample_count: number;
  }>;
  messages: ChatMessage[];
  sync: SyncRun | null;
  stats: ExecutionStats;
  plan?: ExecutionPlan;
  server_time: string;
}

export interface SttCapabilities {
  provider: "deepgram" | "webspeech";
  language: string;
  model: string;
  sample_rate: number;
  endpoint: string | null;
  reason: string | null;
}

export interface AgentCapabilities {
  provider: string;
  model: string;
  configured: boolean;
}

export interface RuntimeCapabilities {
  stt?: SttCapabilities;
  agent?: AgentCapabilities;
}

export interface BootstrapResponse {
  bundle: ExecutionBundle;
  executions: Execution[];
  capabilities?: RuntimeCapabilities;
}

export interface CommandResponse {
  ok: boolean;
  execution_id: string;
  message: ChatMessage | null;
  user_message?: ChatMessage | null;
  tool_trace: ToolTrace[];
  meta: CommandMeta;
  bundle: ExecutionBundle | null;
}

export interface TimerResponse {
  ok: boolean;
  message: string;
  bundle: ExecutionBundle;
  step_completed?: boolean;
}

export interface ResetResponse {
  ok: boolean;
  bundle: ExecutionBundle;
}

export type SyncResponse = {
  ok: boolean;
  status: string;
  message: string;
  bundle: ExecutionBundle;
};

export interface ToolActivity {
  name: string;
  state: "running" | "done" | "failed";
  summary?: string;
  startedAt: number;
}

export type RealtimeEvent =
  | { type: "connected"; execution_id: string; server_time: string; clients: number }
  | { type: "agent_status"; status: AgentState; detail?: string | null }
  | { type: "chat_message"; execution_id: string; message: ChatMessage }
  | { type: "tool_started"; name: string; args?: Record<string, unknown> }
  | {
      type: "tool_finished";
      name: string;
      ok: boolean;
      summary: string;
      duration_ms: number;
    }
  | { type: "step_updated"; step_id: string; position: number; title: string; status: StepStatus }
  | {
      type: "timer_paused";
      step_id: string;
      step_position: number;
      elapsed_seconds: number;
      paused_at: string;
    }
  | {
      type: "timer_resumed";
      step_id: string;
      step_position: number;
      elapsed_seconds: number;
      resumed_at: string;
    }
  | {
      type: "timer_reset";
      step_id: string;
      step_position: number;
      running: boolean;
      paused: boolean;
      previous_elapsed_seconds: number;
    }
  | {
      type: "timer_adjusted";
      step_id: string;
      step_position: number;
      elapsed_seconds: number;
      delta_seconds: number;
    }
  | {
      type: "execution_reverted";
      from_step: { position: number; title: string };
      to_step: { position: number; title: string };
    }
  | { type: "execution_restarted"; lotto: string | null }
  | { type: "step_note_added"; step_id: string; note: string }
  | { type: "step_target_updated"; step_id: string; target_time_seconds: number }
  | {
      type: "timer_started";
      step_id: string;
      step_position: number;
      started_at: string;
      target_time_seconds: number | null;
    }
  | {
      type: "timer_stopped";
      step_id: string;
      step_position: number;
      duration_seconds: number;
      ended_at: string;
    }
  | { type: "execution_completed"; execution_id: string }
  | { type: "sheet_sync_completed"; status: string; detail?: string | null }
  | { type: "recipe_version_saved"; version_id: string; version_label: string }
  | { type: "averages_updated"; recipe_id: string; count: number }
  | { type: "demo_reset"; execution_id: string }
  | { type: "pong"; server_time: string }
  | { type: "error"; message?: string; detail?: string };
