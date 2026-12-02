"use client";

import { useMemo, useState } from "react";
import * as Collapsible from "@radix-ui/react-collapsible";
import {
  Check,
  ChefHat,
  ChevronDown,
  Cpu,
  Loader2,
  Pause,
  Play,
  UserRound,
  Zap,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatClock, formatCompactDuration } from "@/lib/format";
import type { ExecutionPlan, PlanTask, RecipeStep, Substep } from "@/lib/types";
import { cn } from "@/lib/utils";

type Handler = (stepId: string, substepId?: string | null) => void;

interface Props {
  plan: ExecutionPlan;
  steps: RecipeStep[];
  now: number;
  serverTime: string;
  busyStepId: string | null;
  onStart: Handler;
  onPause: Handler;
  onResume: Handler;
  onStop: Handler;
}

interface FocusItem {
  key: string;
  kind: "active" | "next" | "parallel";
  step: RecipeStep;
  substep: Substep | null;
}

function liveSeconds(base: number, running: boolean, now: number, serverTime: string) {
  if (!running) return base;
  return base + Math.max(0, Math.floor((now - new Date(serverTime).getTime()) / 1000));
}

function resolveTask(steps: RecipeStep[], task: PlanTask) {
  const step = steps.find((item) => item.id === task.step_id);
  if (!step) return null;
  const substep = task.substep_id
    ? step.substeps.find((item) => item.id === task.substep_id) ?? null
    : null;
  return { step, substep };
}

/**
 * Cosa mostrare nella riga "Adesso":
 * - i substep in corso / in pausa, altrimenti il prossimo substep da avviare;
 * - in più UN lavoro in parallelo, solo se il piano ottimizzato dice che si
 *   può iniziare adesso (cuoco libero, dipendenze ok, macchinario libero).
 */
function buildFocus(steps: RecipeStep[], plan: ExecutionPlan): FocusItem[] {
  const items: FocusItem[] = [];
  const active: FocusItem[] = [];
  for (const step of steps) {
    for (const substep of step.substeps ?? []) {
      if (substep.status === "running" || substep.status === "paused") {
        active.push({ key: `a-${substep.id}`, kind: "active", step, substep });
      }
    }
    if (!step.substeps?.length && (step.timer.running || step.timer.paused)) {
      active.push({ key: `a-${step.id}`, kind: "active", step, substep: null });
    }
  }
  // Prima il lavoro che impegna il cuoco, poi quello che fa la macchina da sola.
  active.sort(
    (a, b) =>
      Number((b.substep?.estimate.human_seconds ?? 1) > 0) -
      Number((a.substep?.estimate.human_seconds ?? 1) > 0),
  );
  items.push(...active);

  const startable = plan.now
    .map((task) => resolveTask(steps, task))
    .filter((value): value is { step: RecipeStep; substep: Substep | null } => Boolean(value));

  if (!items.length) {
    const first = startable.shift();
    if (first) {
      items.push({
        key: `n-${first.substep?.id ?? first.step.id}`,
        kind: "next",
        ...first,
      });
    } else {
      // Nessun piano disponibile: prossimo substep dello step corrente.
      const current =
        steps.find((step) => step.status === "current") ??
        steps.find((step) => step.status === "pending");
      if (current) {
        const substep = current.substeps.find((sub) => sub.id === current.next_substep_id) ?? null;
        items.push({ key: `n-${substep?.id ?? current.id}`, kind: "next", step: current, substep });
      }
    }
  }

  const busySteps = new Set(items.map((item) => item.step.id));
  const parallel = startable.find((value) => !busySteps.has(value.step.id));
  if (parallel) {
    items.push({
      key: `p-${parallel.substep?.id ?? parallel.step.id}`,
      kind: "parallel",
      ...parallel,
    });
  }
  return items;
}

function FocusRow({
  item,
  now,
  serverTime,
  busy,
  onStart,
  onPause,
  onResume,
  onStop,
}: {
  item: FocusItem;
  now: number;
  serverTime: string;
  busy: boolean;
  onStart: Handler;
  onPause: Handler;
  onResume: Handler;
  onStop: Handler;
}) {
  const { step, substep, kind } = item;
  const timer = substep?.timer ?? step.timer;
  const running = Boolean(timer.running);
  const paused = Boolean(timer.paused) && !running;
  const estimate = substep?.estimate.total_seconds ?? step.estimated_time_seconds ?? 0;
  const human = substep?.estimate.human_seconds ?? 0;
  const machine = substep?.estimate.machine_seconds ?? 0;
  const elapsed = liveSeconds(timer.elapsed_seconds ?? 0, running, now, serverTime);
  const over = (running || paused) && estimate > 0 && elapsed > estimate;
  const machineOnly = Boolean(substep) && human === 0 && machine > 0;
  const total = step.substeps?.length ?? 0;
  const substepId = substep?.id ?? null;

  const label =
    kind === "parallel"
      ? "Nel frattempo"
      : running
        ? machineOnly
          ? "La macchina lavora"
          : "In corso"
        : paused
          ? "In pausa"
          : "Adesso";

  const isMain = kind !== "parallel";

  return (
    <div
      className={cn(
        "px-4",
        isMain
          ? "humamy-frame bg-card py-3"
          : "rounded-md border-2 border-dashed border-success/45 bg-card/70 py-2",
      )}
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "inline-flex shrink-0 items-center gap-1 rounded-sm px-2 py-[3px] text-[12.5px] font-bold leading-none",
              kind === "parallel"
                ? "bg-success/12 text-success"
                : paused
                  ? "bg-secondary text-secondary-foreground"
                  : "bg-signal text-signal-foreground",
            )}
          >
            {kind === "parallel" ? <Zap className="size-3.5" /> : null}
            {running && isMain ? (
              <span className="size-2 rounded-full bg-signal-foreground animate-soft-pulse" />
            ) : null}
            {label}
          </span>
          <span className="truncate text-[13px] text-muted-foreground">
            {step.title} (step {step.position})
            {substep && total ? `, substep ${substep.position} di ${total}` : ""}
          </span>
        </div>
        <div
          className={cn(
            "mt-1.5 truncate font-bold leading-tight tracking-[-0.01em] text-foreground",
            isMain ? "text-[19px]" : "text-[15.5px]",
          )}
        >
          {substep?.description ?? step.title}
        </div>
        <div className="mt-1 flex items-center gap-3 text-[13px] text-muted-foreground">
          <span className="inline-flex items-center gap-1" title="Tempo uomo">
            <UserRound className="size-3.5" />
            <span className="font-mono">{formatCompactDuration(human)}</span>
          </span>
          <span className="inline-flex items-center gap-1" title="Tempo macchina">
            <Cpu className="size-3.5" />
            <span className="font-mono">{formatCompactDuration(machine)}</span>
          </span>
          {kind === "parallel" ? (
            <span className="truncate font-semibold text-success">
              Puoi farlo mentre l&apos;altro lavoro va avanti
            </span>
          ) : machineOnly && running ? (
            <span className="truncate">Sei libero finché la macchina non finisce</span>
          ) : null}
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 sm:justify-end">
      <div
        className={cn(
          "shrink-0 whitespace-nowrap text-right",
          isMain ? "min-w-[112px] sm:min-w-[148px]" : "min-w-[90px]",
        )}
      >
        {running || paused ? (
          <>
            <div
              className={cn(
                "font-mono font-bold leading-none tabular",
                isMain ? "text-[26px] sm:text-[32px]" : "text-[20px]",
                over ? "text-destructive" : "text-foreground",
              )}
            >
              {formatClock(elapsed)}
            </div>
            <div
              className={cn(
                "mt-1 truncate text-[13px] font-semibold",
                over ? "text-destructive" : "text-muted-foreground",
              )}
            >
              {over
                ? `+${formatCompactDuration(elapsed - estimate)} oltre stima`
                : `ancora ${formatCompactDuration(Math.max(0, estimate - elapsed))}`}
            </div>
          </>
        ) : (
          <>
            <div className={cn("font-mono font-bold leading-none tabular", isMain ? "text-[22px] sm:text-[24px]" : "text-[18px]")}>
              {formatCompactDuration(estimate)}
            </div>
            <div className="mt-1 text-[13px] text-muted-foreground">durata stimata</div>
          </>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {running ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="outline"
                onClick={() => onPause(step.id, substepId)}
                disabled={busy}
                aria-label="Metti in pausa"
                className={cn("border-2", isMain ? "size-12" : "size-10")}
              >
                <Pause className="size-5" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Metti in pausa</TooltipContent>
          </Tooltip>
        ) : null}
        {paused ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="outline"
                onClick={() => onResume(step.id, substepId)}
                disabled={busy}
                aria-label="Riprendi"
                className={cn("border-2", isMain ? "size-12" : "size-10")}
              >
                <Play className="size-5" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Riprendi</TooltipContent>
          </Tooltip>
        ) : null}
        {running || paused ? (
          <Button
            onClick={() => onStop(step.id, substepId)}
            disabled={busy}
            className={cn("gap-2 font-bold", isMain ? "h-12 px-5 text-[16px]" : "h-10 px-4 text-[14px]")}
          >
            {busy ? <Loader2 className="size-5 animate-spin" /> : <Check className="size-5" />}
            Fatto
          </Button>
        ) : (
          <Button
            variant={kind === "parallel" ? "outline" : "default"}
            onClick={() => onStart(step.id, substepId)}
            disabled={busy}
            className={cn(
              "gap-2 font-bold",
              isMain ? "h-12 px-5 text-[16px]" : "h-10 border-2 border-success/50 px-4 text-[14px] text-success",
            )}
          >
            {busy ? <Loader2 className="size-5 animate-spin" /> : <Play className="size-5" />}
            Avvia
          </Button>
        )}
      </div>
      </div>
      </div>
    </div>
  );
}

interface Bar {
  key: string;
  lane: string;
  start: number;
  end: number;
  task: PlanTask;
  kind: "human" | "machine";
}

function buildLanes(plan: ExecutionPlan) {
  const bars: Bar[] = [];
  const machineLanes: string[] = [];
  for (const task of plan.tasks) {
    if (task.operator && task.human_seconds > 0) {
      bars.push({
        key: `${task.step_id}-${task.substep_id}-h`,
        lane: task.operator,
        start: task.start_seconds,
        end: task.start_seconds + task.human_seconds,
        task,
        kind: "human",
      });
    }
    if (task.machine_seconds > 0) {
      const lane = task.machinery[0] || "macchina";
      if (!machineLanes.includes(lane)) machineLanes.push(lane);
      bars.push({
        key: `${task.step_id}-${task.substep_id}-m`,
        lane,
        start: task.start_seconds,
        end: task.end_seconds,
        task,
        kind: "machine",
      });
    }
  }
  return { bars, lanes: [...plan.operators, ...machineLanes] };
}

function taskLabel(task: PlanTask) {
  return task.substep_position
    ? `${task.step_position}.${task.substep_position} ${task.description}`
    : `${task.step_position}. ${task.step_title}`;
}

export function SousChefPlan({
  plan,
  steps,
  now,
  serverTime,
  busyStepId,
  onStart,
  onPause,
  onResume,
  onStop,
}: Props) {
  const [open, setOpen] = useState(false);
  const focus = useMemo(() => buildFocus(steps, plan), [steps, plan]);
  const { bars, lanes } = useMemo(() => buildLanes(plan), [plan]);
  const horizon = Math.max(plan.makespan_seconds, 60);

  if (!focus.length && !plan.tasks.length) return null;

  return (
    <div className="border-b border-line px-4 py-3">
      <div className="space-y-2.5">
        {focus.map((item) => (
          <FocusRow
            key={item.key}
            item={item}
            now={now}
            serverTime={serverTime}
            busy={busyStepId === item.step.id}
            onStart={onStart}
            onPause={onPause}
            onResume={onResume}
            onStop={onStop}
          />
        ))}
      </div>

      <Collapsible.Root open={open} onOpenChange={setOpen}>
        <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
          <ChefHat className="size-4 text-primary" />
          <span>
            Fine prevista tra{" "}
            <span className="font-mono font-semibold text-foreground">
              {formatCompactDuration(plan.makespan_seconds)}
            </span>{" "}
            con {plan.operators.length} {plan.operators.length === 1 ? "cuoco" : "cuochi"}
          </span>
          {plan.saving_seconds > 0 ? (
            <span className="rounded-sm bg-success/10 px-1.5 py-0.5 font-semibold text-success">
              {formatCompactDuration(plan.saving_seconds)} risparmiati sul piano in sequenza
            </span>
          ) : null}
          <Collapsible.Trigger asChild>
            <button
              type="button"
              className="ml-auto inline-flex items-center gap-1 font-semibold text-primary hover:underline"
            >
              {open ? "Nascondi piano" : "Vedi piano completo"}
              <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
            </button>
          </Collapsible.Trigger>
        </div>
        <Collapsible.Content>
          <div className="mt-2 space-y-1">
            {lanes.map((lane) => (
              <div key={lane} className="flex items-center gap-1.5">
                <div className="w-28 shrink-0 truncate text-[11.5px] text-muted-foreground" title={lane}>
                  {lane}
                </div>
                <div className="relative h-3 flex-1 overflow-hidden rounded-xs bg-foreground/[0.05]">
                  {bars
                    .filter((bar) => bar.lane === lane)
                    .map((bar) => (
                      <Tooltip key={bar.key}>
                        <TooltipTrigger asChild>
                          <div
                            className={cn(
                              "absolute top-0 h-3 rounded-xs",
                              bar.kind === "human" ? "bg-primary" : "bg-accent/70",
                              bar.task.state !== "planned" && "bg-signal ring-1 ring-foreground/40",
                            )}
                            style={{
                              left: `${(bar.start / horizon) * 100}%`,
                              width: `${Math.max(0.8, ((bar.end - bar.start) / horizon) * 100)}%`,
                            }}
                          />
                        </TooltipTrigger>
                        <TooltipContent>
                          {taskLabel(bar.task)} · {bar.kind === "human" ? "uomo" : "macchina"}{" "}
                          {formatCompactDuration(bar.end - bar.start)} · da +
                          {formatCompactDuration(bar.start)}
                        </TooltipContent>
                      </Tooltip>
                    ))}
                </div>
              </div>
            ))}
            <div className="flex justify-between pl-[7.375rem] font-mono text-[11px] text-muted-foreground">
              <span>ora</span>
              <span>+{formatCompactDuration(horizon / 2)}</span>
              <span>+{formatCompactDuration(horizon)}</span>
            </div>
          </div>
        </Collapsible.Content>
      </Collapsible.Root>
    </div>
  );
}
