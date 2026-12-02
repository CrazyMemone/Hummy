"use client";

import { useEffect, useState } from "react";
import * as Collapsible from "@radix-ui/react-collapsible";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  ChevronDown,
  Circle,
  CircleDot,
  Cpu,
  Loader2,
  Minus,
  Play,
  Plus,
  RotateCcw,
  SkipForward,
  Timer,
  UserRound,
  UsersRound,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  formatClock,
  formatCompactDuration,
  formatGrams,
  formatSignedDuration,
  STEP_STATUS_LABEL,
  SUBSTEP_STATUS_LABEL,
  toNumber,
} from "@/lib/format";
import type { RecipeStep, StepStatus, Substep } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS_ICON = {
  completed: CheckCircle2,
  current: CircleDot,
  pending: Circle,
  skipped: SkipForward,
  error: AlertTriangle,
} satisfies Record<StepStatus, typeof Circle>;

const STATUS_BADGE = {
  completed: "success",
  current: "warning",
  pending: "outline",
  skipped: "secondary",
  error: "destructive",
} as const;

const RESOURCE_ICON = {
  human: UserRound,
  machine: Cpu,
  both: UsersRound,
};

interface Props {
  step: RecipeStep;
  isPrimary: boolean;
  isLast: boolean;
  now: number;
  serverTime: string;
  busy: boolean;
  /** Inizio previsto dal piano ottimizzato (secondi da adesso). */
  plannedStartSeconds?: number | null;
  onStart: (stepId: string, substepId?: string | null) => void;
  onReset: (stepId: string, substepId?: string | null) => void;
  onAdjust: (stepId: string, deltaSeconds: number, substepId?: string | null) => void;
}

function liveSeconds(base: number, running: boolean, now: number, serverTime: string) {
  if (!running) return base;
  return base + Math.max(0, Math.floor((now - new Date(serverTime).getTime()) / 1000));
}

function TimeChip({
  icon: Icon,
  value,
  label,
  muted,
}: {
  icon: typeof Circle;
  value: number;
  label: string;
  muted?: boolean;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          className={cn(
            "inline-flex items-center gap-0.5 font-mono text-[11.5px]",
            muted || !value ? "text-muted-foreground" : "text-muted-foreground/80",
          )}
        >
          <Icon className="size-2.5" />
          {formatCompactDuration(value)}
        </span>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function SubstepRow({
  substep,
  isNext,
  now,
  serverTime,
}: {
  substep: Substep;
  isNext: boolean;
  now: number;
  serverTime: string;
}) {
  const ResourceIcon =
    RESOURCE_ICON[(substep.resource_mode as keyof typeof RESOURCE_ICON) || "human"] || UserRound;
  const running = substep.status === "running";
  const paused = substep.status === "paused";
  const active = running || paused;
  const done = substep.status === "completed" || substep.status === "skipped";
  const estimate = substep.estimate?.total_seconds ?? toNumber(substep.ideal_time_seconds);
  const elapsed = liveSeconds(substep.timer?.elapsed_seconds ?? 0, running, now, serverTime);
  const over = active && estimate > 0 && elapsed > estimate;
  const actual = substep.actual_duration_seconds;

  return (
    <div
      className={cn(
        "rounded-lg border px-2.5 py-1.5 transition-colors",
        running
          ? "border-signal bg-signal/[0.14] shadow-[inset_5px_0_0_0_var(--color-signal)]"
          : paused
            ? "border-signal/60 bg-signal/[0.07] shadow-[inset_5px_0_0_0_var(--color-signal)]"
            : isNext
              ? "border-primary/20 bg-foreground/[0.02]"
              : "border-line bg-foreground/[0.015]",
      )}
    >
      <div className="flex items-center gap-2">
        <span
          className={cn(
            "grid size-4 shrink-0 place-items-center rounded-full font-mono text-[11.5px]",
            done
              ? "bg-success/15 text-success"
              : active
                ? "bg-signal text-signal-foreground"
                : "bg-foreground/[0.06] text-muted-foreground",
          )}
        >
          {done ? <CheckCircle2 className="size-2.5" /> : substep.position}
        </span>
        <ResourceIcon className="size-3 shrink-0 text-muted-foreground" />
        <span
          className={cn(
            "min-w-0 flex-1 truncate text-[13px]",
            done
              ? "text-foreground/55 line-through decoration-foreground/20"
              : active
                ? "font-semibold text-foreground"
                : "text-foreground/85",
          )}
        >
          {substep.description}
        </span>
        {active ? (
          <span className="shrink-0 rounded-sm bg-signal px-1.5 py-0.5 text-[11.5px] font-bold text-signal-foreground">
            Adesso
          </span>
        ) : null}
        {substep.weight_g ? (
          <span className="hidden font-mono text-[11.5px] text-muted-foreground xl:inline">
            {formatGrams(substep.weight_g)}
          </span>
        ) : null}

        {active ? (
          <span
            className={cn(
              "font-mono text-[13px] font-semibold",
              over ? "text-destructive" : "text-foreground",
            )}
          >
            {formatClock(elapsed)}
          </span>
        ) : done ? (
          <span className="font-mono text-[12px] text-success/90">
            {substep.status === "skipped"
              ? "saltato"
              : actual
                ? formatCompactDuration(actual)
                : "fatto"}
          </span>
        ) : null}

      </div>

      <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 pl-6">
        <TimeChip icon={UserRound} value={substep.estimate?.human_seconds ?? 0} label="Tempo uomo" />
        <TimeChip icon={Cpu} value={substep.estimate?.machine_seconds ?? 0} label="Tempo macchina" />
        <TimeChip icon={Timer} value={estimate} label="Tempo totale substep" />
        {substep.average ? (
          <span className="font-mono text-[11.5px] text-accent/80">
            media ×{substep.average.samples}
            {substep.base.total_seconds
              ? ` · base ${formatCompactDuration(substep.base.total_seconds)}`
              : ""}
          </span>
        ) : (
          <span className="text-[11.5px] text-muted-foreground">base</span>
        )}
        {active ? (
          <span className="text-[11.5px] text-primary/70">
            {SUBSTEP_STATUS_LABEL[substep.status]}
            {over ? " · oltre stima" : ""}
          </span>
        ) : null}
        {done && actual && estimate ? (
          <span
            className={cn(
              "font-mono text-[11.5px]",
              actual > estimate ? "text-destructive/75" : "text-success/75",
            )}
          >
            {formatSignedDuration(actual - estimate)}
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function TimelineStep({
  step,
  isPrimary,
  isLast,
  now,
  serverTime,
  busy,
  plannedStartSeconds,
  onStart,
  onReset,
  onAdjust,
}: Props) {
  const [expanded, setExpanded] = useState(isPrimary);
  const isRunning = step.timer.running;
  const isPaused = Boolean(step.timer.paused) && !isRunning;

  useEffect(() => {
    if (isPrimary || isRunning) setExpanded(true);
  }, [isPrimary, isRunning]);

  const Icon = STATUS_ICON[step.status] ?? Circle;
  const substeps = step.substeps ?? [];
  const hasSubsteps = substeps.length > 0;
  const target = toNumber(step.target_time_seconds);
  const estimated = toNumber(step.estimated_time_seconds, target);
  const stepElapsed = liveSeconds(step.timer.elapsed_seconds, isRunning, now, serverTime);
  const actual = step.actual_duration_seconds;
  const activeSub = substeps.find((sub) => sub.id === step.active_substep_id) ?? null;
  const nextSub = substeps.find((sub) => sub.id === step.next_substep_id) ?? null;
  const activeTimer = isRunning || isPaused;

  // Cronometro principale: il substep attivo (se c'è), altrimenti lo step.
  const clockElapsed = activeSub
    ? liveSeconds(activeSub.timer.elapsed_seconds, activeSub.status === "running", now, serverTime)
    : stepElapsed;
  const clockTarget = activeSub ? activeSub.estimate.total_seconds : estimated;
  const overTarget = Boolean(activeTimer && clockTarget && clockElapsed > clockTarget);
  const progress = clockTarget ? Math.min(100, (clockElapsed / clockTarget) * 100) : 0;
  const stepProgress = estimated ? Math.min(100, (stepElapsed / estimated) * 100) : 0;

  const reference = actual ?? (activeTimer ? stepElapsed : null);
  const delta = reference !== null && estimated ? reference - estimated : null;
  const isCompleted = step.status === "completed";
  const isCurrentReady = isPrimary && !isRunning && !isPaused && !isCompleted;
  const canOperate = step.status === "pending" || step.status === "current";
  const average = toNumber(step.average_duration_seconds);
  const doneSubs = substeps.filter((sub) => sub.status === "completed" || sub.status === "skipped").length;
  const activeId = activeSub?.id ?? null;

  return (
    <div className="relative flex gap-2.5 pb-2">
      <div className="relative flex w-7 shrink-0 flex-col items-center pt-2.5">
        <div
          className={cn(
            "relative z-10 grid size-8 place-items-center rounded-sm border-2 text-[13px] font-mono font-bold transition-colors",
            isCompleted && "border-success bg-success text-success-foreground",
            isRunning && "border-signal bg-signal text-signal-foreground",
            isPaused && "border-signal bg-card text-foreground",
            isCurrentReady && "border-signal bg-card text-foreground",
            step.status === "pending" && "border-border bg-card text-muted-foreground",
            step.status === "error" && "border-destructive/40 bg-destructive/10 text-destructive",
          )}
        >
          {String(step.position).padStart(2, "0")}
        </div>
        {!isLast && (
          <div
            className={cn(
              "absolute left-1/2 top-9 h-[calc(100%-4px)] w-px -translate-x-1/2",
              isCompleted ? "bg-success/50" : "bg-border",
            )}
          />
        )}
      </div>

      <div
        className={cn(
          "min-w-0 flex-1 overflow-hidden rounded-md border transition-colors",
          isRunning
            ? "border-signal bg-card shadow-[inset_5px_0_0_0_var(--color-signal)]"
            : isPaused
              ? "border-signal/70 bg-card shadow-[inset_5px_0_0_0_var(--color-signal)]"
              : isCurrentReady
                ? "border-border bg-card shadow-[inset_5px_0_0_0_var(--color-signal)]"
                : isCompleted
                  ? "border-line bg-card/60 shadow-[inset_5px_0_0_0_var(--color-success)]"
                  : "border-line bg-card/80",
        )}
      >
        <Collapsible.Root open={expanded} onOpenChange={setExpanded}>
          <Collapsible.Trigger asChild>
            <button type="button" className="w-full px-3 py-2 text-left outline-none">
              <div className="flex items-start gap-2.5">
                <Icon
                  className={cn(
                    "mt-0.5 size-4 shrink-0",
                    isCompleted && "text-success",
                    isRunning && "text-primary animate-soft-pulse",
                    isPaused && "text-primary",
                    isCurrentReady && "text-primary",
                    step.status === "pending" && "text-muted-foreground",
                    step.status === "error" && "text-destructive",
                  )}
                />

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={cn(
                        "text-[11.5px] font-medium",
                        activeTimer || isCurrentReady ? "text-primary/80" : "text-muted-foreground",
                      )}
                    >
                      Step {String(step.position).padStart(2, "0")}
                    </span>
                    <Badge
                      variant={STATUS_BADGE[step.status]}
                      className={cn(isRunning && "animate-soft-pulse")}
                    >
                      {isRunning
                        ? "In corso"
                        : isPaused
                          ? "In pausa"
                          : STEP_STATUS_LABEL[step.status]}
                    </Badge>
                    {hasSubsteps ? (
                      <span className="font-mono text-[11.5px] text-muted-foreground">
                        {doneSubs}/{substeps.length} substep
                      </span>
                    ) : null}
                    {step.depends_on && step.depends_on.length && !isCompleted ? (
                      <span className="text-[11.5px] text-muted-foreground">
                        dopo step {step.depends_on.join(", ")}
                      </span>
                    ) : null}
                  </div>

                  <h3
                    className={cn(
                      "mt-0.5 truncate text-[14.5px] font-medium tracking-tight",
                      step.status === "pending" ? "text-foreground/70" : "text-foreground",
                    )}
                  >
                    {step.title}
                  </h3>

                  <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[12.5px] text-muted-foreground/70">
                    <span className="inline-flex min-w-0 items-center gap-1">
                      <Cpu className="size-2.5 shrink-0" />
                      <span className="truncate">{step.machinery || "Banco cucina"}</span>
                    </span>
                    {step.assigned_chef ? (
                      <span className="inline-flex items-center gap-1">
                        <UserRound className="size-2.5" />
                        {step.assigned_chef}
                      </span>
                    ) : null}
                    {hasSubsteps ? (
                      <span className="inline-flex items-center gap-1.5 font-mono text-[12px]">
                        <span title="Tempo uomo">
                          <UserRound className="mr-0.5 inline size-2.5" />
                          {formatCompactDuration(step.human_time_seconds)}
                        </span>
                        <span title="Tempo macchina">
                          <Cpu className="mr-0.5 inline size-2.5" />
                          {formatCompactDuration(step.machine_time_seconds)}
                        </span>
                      </span>
                    ) : null}
                    {average > 0 ? (
                      <span className="text-accent/80">media {formatCompactDuration(average)}</span>
                    ) : null}
                    {!activeTimer && !isCompleted && plannedStartSeconds != null ? (
                      <span className="inline-flex items-center gap-1 text-primary/70">
                        <CalendarClock className="size-2.5" />
                        {plannedStartSeconds <= 0
                          ? "da avviare ora"
                          : `inizio previsto tra ${formatCompactDuration(plannedStartSeconds)}`}
                      </span>
                    ) : null}
                  </div>

                  {activeTimer && isPrimary ? (
                    <div className="mt-1.5 space-y-1">
                      <div className="flex items-center justify-between gap-3 text-[11.5px] text-muted-foreground">
                        <span className="truncate">
                          {isPaused ? "in pausa" : "step in corso"} ·{" "}
                          <span className="font-mono text-foreground/80">
                            {formatClock(stepElapsed)}
                          </span>{" "}
                          / {formatCompactDuration(estimated)}
                        </span>
                        <span className="shrink-0 font-mono">
                          {hasSubsteps ? `${doneSubs}/${substeps.length} substep` : "step"}
                        </span>
                      </div>
                      <Progress
                        value={stepProgress}
                        className="h-1"
                        indicatorClassName="bg-primary/80"
                      />
                    </div>
                  ) : activeTimer ? (
                    <div className="mt-1.5">
                      <div className="flex items-end justify-between gap-3">
                        <div className="min-w-0">
                          <div
                            className={cn(
                              "font-mono text-[17px] font-semibold leading-none tracking-tight",
                              overTarget
                                ? "text-destructive"
                                : isPaused
                                  ? "text-muted-foreground"
                                  : "text-foreground",
                            )}
                          >
                            {formatClock(clockElapsed)}
                          </div>
                          <div className="mt-1 truncate text-[11.5px] text-muted-foreground">
                            {activeSub
                              ? `substep ${activeSub.position}/${substeps.length} · ${activeSub.description}`
                              : isPaused
                                ? "in pausa"
                                : "tempo reale"}{" "}
                            · stima {formatCompactDuration(clockTarget)}
                          </div>
                        </div>
                        <div className="shrink-0 text-right">
                          {overTarget ? (
                            <Badge variant="destructive">oltre stima</Badge>
                          ) : isPaused ? (
                            <Badge variant="secondary">In pausa</Badge>
                          ) : (
                            <span className="font-mono text-[12.5px] text-muted-foreground">
                              −{formatClock(Math.max(0, clockTarget - clockElapsed))}
                            </span>
                          )}
                          {hasSubsteps ? (
                            <div className="mt-1 font-mono text-[11.5px] text-muted-foreground">
                              step {formatClock(stepElapsed)} / {formatCompactDuration(estimated)}
                            </div>
                          ) : null}
                        </div>
                      </div>
                      <Progress
                        value={progress}
                        className="mt-2 h-1"
                        indicatorClassName={overTarget ? "bg-destructive" : "bg-primary"}
                      />
                      {hasSubsteps ? (
                        <Progress
                          value={stepProgress}
                          className="mt-1 h-0.5 opacity-60"
                          indicatorClassName="bg-accent"
                        />
                      ) : null}
                    </div>
                  ) : isCompleted ? (
                    <div className="mt-2 flex items-center gap-2 text-[12.5px]">
                      <span className="font-mono text-success">
                        {formatClock(actual ?? target)}
                      </span>
                      {delta !== null && estimated ? (
                        <span
                          className={cn(
                            "font-mono",
                            delta > 0 ? "text-destructive/80" : "text-success/80",
                          )}
                        >
                          {formatSignedDuration(delta)}
                        </span>
                      ) : null}
                    </div>
                  ) : (
                    <div className="mt-2 flex items-center gap-2 text-[12.5px] text-muted-foreground">
                      <Timer className="size-3" />
                      {hasSubsteps ? "Totale Σ substep" : "Target"} {formatCompactDuration(estimated || target)}
                      {stepElapsed > 0 ? (
                        <span className="font-mono text-muted-foreground">
                          · fatto {formatCompactDuration(stepElapsed)}
                        </span>
                      ) : null}
                      {isCurrentReady ? (
                        <Badge variant="warning" className="ml-1 h-4 px-1.5 text-[11.5px]">
                          Pronto
                        </Badge>
                      ) : null}
                    </div>
                  )}
                </div>

                <ChevronDown
                  className={cn(
                    "mt-1 size-3.5 shrink-0 text-muted-foreground transition-transform",
                    expanded && "rotate-180",
                  )}
                />
              </div>
            </button>
          </Collapsible.Trigger>

          <Collapsible.Content>
            <div className="border-t border-line px-3 py-2">
              <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                {step.description_synthetic || step.description_verbose || "Nessuna descrizione."}
              </p>

              {step.description_verbose &&
              step.description_verbose !== step.description_synthetic ? (
                <details className="group mt-2">
                  <summary className="cursor-pointer list-none text-[12.5px] font-medium text-primary/70 hover:text-primary">
                    Istruzioni complete
                  </summary>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-muted-foreground/80">
                    {step.description_verbose}
                  </p>
                </details>
              ) : null}

              {hasSubsteps ? (
                <div className="mt-3">
                  <div className="mb-1.5 flex items-center justify-between text-[11.5px] font-medium text-muted-foreground">
                    <span>Substep in ordine di ricetta</span>
                    <span className="inline-flex items-center gap-2 normal-case tracking-normal text-muted-foreground">
                      <UserRound className="size-2.5" /> uomo
                      <Cpu className="size-2.5" /> macchina
                      <Timer className="size-2.5" /> totale
                    </span>
                  </div>
                  <div className="space-y-1">
                    {substeps.map((substep) => (
                      <SubstepRow
                        key={substep.id}
                        substep={substep}
                        isNext={substep.id === step.next_substep_id}
                        now={now}
                        serverTime={serverTime}
                      />
                    ))}
                  </div>
                </div>
              ) : null}

              <div className="mt-3 grid grid-cols-4 gap-1.5">
                {[
                  {
                    label: hasSubsteps ? "Totale Σ" : "Target",
                    value: formatCompactDuration(target),
                  },
                  {
                    label: "Stima",
                    value: formatCompactDuration(estimated),
                  },
                  {
                    label: isRunning ? "In corso" : "Reale",
                    value: activeTimer
                      ? formatClock(stepElapsed)
                      : actual !== null
                        ? formatClock(actual)
                        : stepElapsed
                          ? formatClock(stepElapsed)
                          : "—",
                  },
                  {
                    label: "Media",
                    value: average ? formatCompactDuration(average) : "—",
                  },
                ].map((cell) => (
                  <div
                    key={cell.label}
                    className="rounded-lg border border-line bg-foreground/[0.015] px-2 py-1.5"
                  >
                    <div className="text-[11.5px] text-muted-foreground">
                      {cell.label}
                    </div>
                    <div className="mt-0.5 font-mono text-[13px] text-foreground/85">{cell.value}</div>
                  </div>
                ))}
              </div>

              {step.notes ? (
                <p className="mt-2 rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-1.5 text-[12.5px] italic text-muted-foreground/75">
                  “{step.notes}”
                </p>
              ) : null}

              {(isPrimary && activeTimer) || (!isPrimary && canOperate && !activeTimer) ? (
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  {isPrimary && activeTimer ? (
                    <>
                      <span className="text-[11.5px] text-muted-foreground">
                        Correggi timer
                      </span>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            size="iconSm"
                            variant="outline"
                            onClick={() => onReset(step.id, activeId)}
                            disabled={busy}
                            aria-label="Azzera timer"
                          >
                            <RotateCcw className="size-3.5" />
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>Azzera il substep senza completarlo</TooltipContent>
                      </Tooltip>
                      <div className="flex items-center gap-1 rounded-lg border border-line bg-foreground/[0.02] p-1">
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button
                              size="iconSm"
                              variant="ghost"
                              onClick={() => onAdjust(step.id, -60, activeId)}
                              disabled={busy}
                              aria-label="Togli un minuto"
                            >
                              <Minus className="size-3" />
                            </Button>
                          </TooltipTrigger>
                          <TooltipContent>Togli 1 minuto</TooltipContent>
                        </Tooltip>
                        <span className="px-0.5 text-[11.5px] text-muted-foreground">
                          1 min
                        </span>
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button
                              size="iconSm"
                              variant="ghost"
                              onClick={() => onAdjust(step.id, 60, activeId)}
                              disabled={busy}
                              aria-label="Aggiungi un minuto"
                            >
                              <Plus className="size-3" />
                            </Button>
                          </TooltipTrigger>
                          <TooltipContent>Aggiungi 1 minuto</TooltipContent>
                        </Tooltip>
                      </div>
                    </>
                  ) : (
                    <Button
                      size="sm"
                      onClick={() => onStart(step.id, nextSub?.id)}
                      disabled={busy}
                      className="h-7 gap-1.5 text-[13px]"
                    >
                      {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                      {nextSub
                        ? `Avvia substep ${nextSub.position}/${substeps.length}`
                        : hasSubsteps
                          ? "Avvia step"
                          : "Avvia timer"}
                    </Button>
                  )}
                </div>
              ) : null}
            </div>
          </Collapsible.Content>
        </Collapsible.Root>
      </div>
    </div>
  );
}
