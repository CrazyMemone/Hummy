"use client";

import { useEffect, useState } from "react";
import * as Collapsible from "@radix-ui/react-collapsible";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  Circle,
  CircleDot,
  Cpu,
  Loader2,
  Minus,
  Pause,
  Play,
  Plus,
  RotateCcw,
  SkipForward,
  Square,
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
  toNumber,
} from "@/lib/format";
import type { RecipeStep, StepStatus } from "@/lib/types";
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
  onStart: (stepId: string) => void;
  onStop: (stepId: string) => void;
  onPause: (stepId: string) => void;
  onResume: (stepId: string) => void;
  onReset: (stepId: string) => void;
  onAdjust: (stepId: string, deltaSeconds: number) => void;
  onSkip: (stepId: string) => void;
}

export function TimelineStep({
  step,
  isPrimary,
  isLast,
  now,
  serverTime,
  busy,
  onStart,
  onStop,
  onPause,
  onResume,
  onReset,
  onAdjust,
  onSkip,
}: Props) {
  const [expanded, setExpanded] = useState(isPrimary);

  useEffect(() => {
    if (isPrimary) setExpanded(true);
  }, [isPrimary]);

  const Icon = STATUS_ICON[step.status] ?? Circle;
  const target = toNumber(step.target_time_seconds);
  const baseElapsed = step.timer.elapsed_seconds;
  const liveElapsed = step.timer.running
    ? baseElapsed + Math.max(0, Math.floor((now - new Date(serverTime).getTime()) / 1000))
    : baseElapsed;
  const actual = step.actual_duration_seconds;
  const isRunning = step.timer.running;
  const isPaused = Boolean(step.timer.paused) && !isRunning;
  const reference = actual ?? (isRunning || isPaused ? liveElapsed : null);
  const delta = reference !== null && target ? reference - target : null;
  const overTarget = Boolean((isRunning || isPaused) && target && liveElapsed > target);
  const progress = target ? Math.min(100, (liveElapsed / target) * 100) : 0;
  const isCompleted = step.status === "completed";
  const isCurrentReady = isPrimary && !isRunning && !isPaused && !isCompleted;
  const canOperate = step.status === "pending" || step.status === "current";
  const average = toNumber(step.average_duration_seconds);
  const activeTimer = isRunning || isPaused;

  return (
    <div className="relative flex gap-3 pb-3">
      <div className="relative flex w-7 shrink-0 flex-col items-center pt-2.5">
        <div
          className={cn(
            "relative z-10 grid size-7 place-items-center rounded-full border text-[10px] font-mono font-semibold transition-colors",
            isCompleted && "border-success/30 bg-success/12 text-success",
            isRunning && "border-primary/50 bg-primary text-primary-foreground amber-glow",
            isPaused && "border-primary/30 bg-primary/10 text-primary",
            isCurrentReady && "border-primary/30 bg-primary/10 text-primary",
            step.status === "pending" && "border-foreground/10 bg-panel text-muted-foreground/50",
            step.status === "error" && "border-destructive/40 bg-destructive/10 text-destructive",
          )}
        >
          {String(step.position).padStart(2, "0")}
        </div>
        {!isLast && (
          <div
            className={cn(
              "absolute left-1/2 top-9 h-[calc(100%-4px)] w-px -translate-x-1/2",
              isCompleted ? "bg-success/20" : "bg-foreground/[0.08]",
            )}
          />
        )}
      </div>

      <div
        className={cn(
          "min-w-0 flex-1 overflow-hidden rounded-xl border transition-colors",
          isRunning
            ? "border-primary/35 bg-gradient-to-br from-primary/[0.075] via-card to-card amber-glow"
            : isPaused
              ? "border-primary/25 bg-primary/[0.04]"
              : isCurrentReady
                ? "border-primary/25 bg-primary/[0.035]"
                : isCompleted
                  ? "border-line bg-foreground/[0.015]"
                  : "border-line bg-foreground/[0.015]",
        )}
      >
        <Collapsible.Root open={expanded} onOpenChange={setExpanded}>
          <Collapsible.Trigger asChild>
            <button type="button" className="w-full px-3.5 py-3 text-left outline-none">
              <div className="flex items-start gap-2.5">
                <Icon
                  className={cn(
                    "mt-0.5 size-4 shrink-0",
                    isCompleted && "text-success",
                    isRunning && "text-primary animate-soft-pulse",
                    isPaused && "text-primary",
                    isCurrentReady && "text-primary",
                    step.status === "pending" && "text-muted-foreground/35",
                    step.status === "error" && "text-destructive",
                  )}
                />

                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={cn(
                        "text-[9px] font-medium uppercase tracking-[0.16em]",
                        activeTimer || isCurrentReady ? "text-primary/80" : "text-muted-foreground/45",
                      )}
                    >
                      Step {String(step.position).padStart(2, "0")}
                    </span>
                    <Badge
                      variant={STATUS_BADGE[step.status]}
                      className={cn(isRunning && "animate-soft-pulse")}
                    >
                      {isRunning
                        ? "IN CORSO"
                        : isPaused
                          ? "IN PAUSA"
                          : STEP_STATUS_LABEL[step.status].toUpperCase()}
                    </Badge>
                    {step.timer_required && !activeTimer ? (
                      <span className="inline-flex items-center gap-1 text-[9px] text-muted-foreground/50">
                        <Timer className="size-2.5" />
                        timer
                      </span>
                    ) : null}
                  </div>

                  <h3
                    className={cn(
                      "mt-1 truncate text-[13.5px] font-medium tracking-tight",
                      step.status === "pending" ? "text-foreground/70" : "text-foreground",
                    )}
                  >
                    {step.title}
                  </h3>

                  <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[10px] text-muted-foreground/70">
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
                    {step.substeps.length ? (
                      <span>{step.substeps.length} substep</span>
                    ) : null}
                    {average > 0 ? (
                      <span className="text-accent/80">media {formatCompactDuration(average)}</span>
                    ) : null}
                  </div>

                  {activeTimer ? (
                    <div className="mt-2.5">
                      <div className="flex items-end justify-between gap-3">
                        <div>
                          <div
                            className={cn(
                              "font-mono text-[22px] font-semibold leading-none tracking-tight",
                              overTarget
                                ? "text-destructive"
                                : isPaused
                                  ? "text-primary/75"
                                  : "text-primary",
                            )}
                          >
                            {formatClock(liveElapsed)}
                          </div>
                          <div className="mt-1 text-[9px] uppercase tracking-[0.16em] text-muted-foreground/55">
                            {isPaused ? "in pausa" : "tempo reale"} · target{" "}
                            {formatCompactDuration(target)}
                          </div>
                        </div>
                        <div className="text-right">
                          {overTarget ? (
                            <Badge variant="destructive">oltre target</Badge>
                          ) : isPaused ? (
                            <Badge variant="warning">PAUSA</Badge>
                          ) : (
                            <span className="font-mono text-[10px] text-muted-foreground">
                              −{formatClock(Math.max(0, target - liveElapsed))}
                            </span>
                          )}
                        </div>
                      </div>
                      <Progress
                        value={progress}
                        className="mt-2 h-1"
                        indicatorClassName={overTarget ? "bg-destructive" : "bg-primary"}
                      />
                    </div>
                  ) : isCompleted ? (
                    <div className="mt-2 flex items-center gap-2 text-[10px]">
                      <span className="font-mono text-success">
                        {formatClock(actual ?? target)}
                      </span>
                      {delta !== null && target ? (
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
                    <div className="mt-2 flex items-center gap-2 text-[10px] text-muted-foreground">
                      <Timer className="size-3" />
                      Target {formatCompactDuration(target)}
                      {isCurrentReady ? (
                        <Badge variant="warning" className="ml-1 h-4 px-1.5 text-[8px]">
                          PRONTO
                        </Badge>
                      ) : null}
                    </div>
                  )}
                </div>

                <ChevronDown
                  className={cn(
                    "mt-1 size-3.5 shrink-0 text-muted-foreground/40 transition-transform",
                    expanded && "rotate-180",
                  )}
                />
              </div>
            </button>
          </Collapsible.Trigger>

          <Collapsible.Content>
            <div className="border-t border-line px-3.5 py-3">
              <p className="text-[11.5px] leading-relaxed text-muted-foreground">
                {step.description_synthetic || step.description_verbose || "Nessuna descrizione."}
              </p>

              {step.description_verbose &&
              step.description_verbose !== step.description_synthetic ? (
                <details className="group mt-2">
                  <summary className="cursor-pointer list-none text-[10px] font-medium text-primary/70 hover:text-primary">
                    Istruzioni complete
                  </summary>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground/80">
                    {step.description_verbose}
                  </p>
                </details>
              ) : null}

              {step.substeps.length > 0 ? (
                <div className="mt-3">
                  <div className="mb-1.5 text-[9px] font-medium uppercase tracking-[0.16em] text-muted-foreground/55">
                    Substep
                  </div>
                  <div className="space-y-1">
                    {step.substeps.map((substep) => {
                      const ResourceIcon =
                        RESOURCE_ICON[(substep.resource_mode as keyof typeof RESOURCE_ICON) || "human"] ||
                        UserRound;
                      return (
                        <div
                          key={substep.id}
                          className="flex items-center gap-2 rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-1.5"
                        >
                          <span className="font-mono text-[9px] text-muted-foreground/40">
                            {substep.position}
                          </span>
                          <ResourceIcon className="size-3 shrink-0 text-muted-foreground/50" />
                          <span className="min-w-0 flex-1 truncate text-[10.5px] text-foreground/80">
                            {substep.description}
                          </span>
                          {substep.weight_g ? (
                            <span className="hidden font-mono text-[9px] text-muted-foreground/50 sm:inline">
                              {formatGrams(substep.weight_g)}
                            </span>
                          ) : null}
                          <span className="font-mono text-[9px] text-muted-foreground/70">
                            {formatCompactDuration(substep.ideal_time_seconds)}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              <div className="mt-3 grid grid-cols-3 gap-1.5">
                <div className="rounded-lg border border-line bg-foreground/[0.015] px-2 py-1.5">
                  <div className="text-[8px] uppercase tracking-[0.14em] text-muted-foreground/45">
                    Target
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-foreground/85">
                    {formatCompactDuration(target)}
                  </div>
                </div>
                <div className="rounded-lg border border-line bg-foreground/[0.015] px-2 py-1.5">
                  <div className="text-[8px] uppercase tracking-[0.14em] text-muted-foreground/45">
                    {isRunning ? "In corso" : "Reale"}
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-foreground/85">
                    {isRunning
                      ? formatClock(liveElapsed)
                      : actual !== null
                        ? formatClock(actual)
                        : "—"}
                  </div>
                </div>
                <div className="rounded-lg border border-line bg-foreground/[0.015] px-2 py-1.5">
                  <div className="text-[8px] uppercase tracking-[0.14em] text-muted-foreground/45">
                    Media
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-foreground/85">
                    {average ? formatCompactDuration(average) : "—"}
                  </div>
                </div>
              </div>

              {step.notes ? (
                <p className="mt-2 rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-1.5 text-[10px] italic text-muted-foreground/75">
                  “{step.notes}”
                </p>
              ) : null}

              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                {canOperate && !activeTimer ? (
                  <Button
                    size="sm"
                    onClick={() => onStart(step.id)}
                    disabled={busy}
                    className="h-8 gap-1.5"
                  >
                    {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                    Avvia timer
                  </Button>
                ) : null}

                {activeTimer ? (
                  <Button
                    size="sm"
                    variant="destructive"
                    onClick={() => onStop(step.id)}
                    disabled={busy}
                    className="h-8 gap-1.5"
                  >
                    {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Square className="size-3.5" />}
                    Ferma e completa
                  </Button>
                ) : null}

                {isRunning ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        size="iconSm"
                        variant="outline"
                        onClick={() => onPause(step.id)}
                        disabled={busy}
                        aria-label="Metti in pausa"
                      >
                        <Pause className="size-3.5" />
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Metti in pausa senza completare</TooltipContent>
                  </Tooltip>
                ) : null}

                {isPaused ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        size="iconSm"
                        variant="outline"
                        onClick={() => onResume(step.id)}
                        disabled={busy}
                        aria-label="Riprendi timer"
                      >
                        <Play className="size-3.5" />
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Riprendi il timer</TooltipContent>
                  </Tooltip>
                ) : null}

                {activeTimer ? (
                  <>
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Button
                          size="iconSm"
                          variant="outline"
                          onClick={() => onReset(step.id)}
                          disabled={busy}
                          aria-label="Azzera timer"
                        >
                          <RotateCcw className="size-3.5" />
                        </Button>
                      </TooltipTrigger>
                      <TooltipContent>Azzera timer senza completare lo step</TooltipContent>
                    </Tooltip>

                    <div className="flex items-center gap-1 rounded-lg border border-line bg-foreground/[0.02] p-1">
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            size="iconSm"
                            variant="ghost"
                            onClick={() => onAdjust(step.id, -60)}
                            disabled={busy}
                            aria-label="Togli un minuto"
                          >
                            <Minus className="size-3" />
                          </Button>
                        </TooltipTrigger>
                        <TooltipContent>Togli 1 minuto</TooltipContent>
                      </Tooltip>
                      <span className="px-0.5 text-[8px] uppercase tracking-[0.12em] text-muted-foreground/50">
                        1 min
                      </span>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <Button
                            size="iconSm"
                            variant="ghost"
                            onClick={() => onAdjust(step.id, 60)}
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
                ) : null}

                {canOperate ? (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => onSkip(step.id)}
                        disabled={busy}
                        className="h-8 gap-1 text-muted-foreground"
                      >
                        <SkipForward className="size-3.5" />
                        Salta
                      </Button>
                    </TooltipTrigger>
                    <TooltipContent>Salta lo step senza completarlo</TooltipContent>
                  </Tooltip>
                ) : null}

                {isCompleted ? (
                  <Badge variant="success" className="h-7 gap-1 px-2.5">
                    <CheckCircle2 className="size-3" />
                    Completato in {formatCompactDuration(actual ?? target)}
                  </Badge>
                ) : null}
              </div>
            </div>
          </Collapsible.Content>
        </Collapsible.Root>
      </div>
    </div>
  );
}
