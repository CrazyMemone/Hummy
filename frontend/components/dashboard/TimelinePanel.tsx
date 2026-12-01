"use client";

import { useEffect, useRef } from "react";
import { Activity, Clock3, Flag, Hourglass, Layers3, Undo2 } from "lucide-react";

import { SousChefPlan } from "@/components/dashboard/SousChefPlan";
import { TimelineStep } from "@/components/dashboard/TimelineStep";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatClock, formatCompactDuration, formatTime } from "@/lib/format";
import { useServerNow } from "@/hooks/useServerNow";
import { useHummyStore } from "@/store/useHummyStore";

export function TimelinePanel() {
  const bundle = useHummyStore((state) => state.bundle);
  const actionBusy = useHummyStore((state) => state.actionBusy);
  const resetting = useHummyStore((state) => state.resetting);
  const startTimer = useHummyStore((state) => state.startTimer);
  const stopTimer = useHummyStore((state) => state.stopTimer);
  const pauseTimer = useHummyStore((state) => state.pauseTimer);
  const resumeTimer = useHummyStore((state) => state.resumeTimer);
  const resetTimer = useHummyStore((state) => state.resetTimer);
  const adjustTimer = useHummyStore((state) => state.adjustTimer);
  const skipStep = useHummyStore((state) => state.skipStep);
  const revertStep = useHummyStore((state) => state.revertStep);
  const now = useServerNow();
  const stepRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const listRef = useRef<HTMLDivElement>(null);
  const currentId = bundle?.execution.current_step_id;

  useEffect(() => {
    if (!currentId) return;
    const timeout = setTimeout(() => {
      const container = listRef.current;
      const element = stepRefs.current[currentId];
      if (!container || !element) return;
      const containerRect = container.getBoundingClientRect();
      const elementRect = element.getBoundingClientRect();
      // Scroll only the timeline list (never the page): align the current step
      // to the bottom edge so completed steps above stay visible.
      if (elementRect.bottom > containerRect.bottom) {
        container.scrollTo({
          top: container.scrollTop + (elementRect.bottom - containerRect.bottom) + 12,
          behavior: "smooth",
        });
      } else if (elementRect.top < containerRect.top) {
        container.scrollTo({
          top: container.scrollTop - (containerRect.top - elementRect.top) - 12,
          behavior: "smooth",
        });
      }
    }, 300);
    return () => clearTimeout(timeout);
  }, [currentId]);

  if (!bundle) return null;

  const { steps, stats, execution, version } = bundle;
  const startedAt = new Date(execution.started_at).getTime();
  const liveElapsed = Math.max(0, Math.floor((now - startedAt) / 1000));
  const remaining = Math.max(0, stats.estimated_remaining_seconds);
  const eta = new Date(now + remaining * 1000);
  const completed = stats.completed_steps;
  const total = stats.total_steps;
  const current = steps.find((step) => step.id === currentId);

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-panel">
      <div className="flex items-start gap-3 border-b border-line px-4 py-3">
        <div className="grid size-9 shrink-0 place-items-center rounded-xl border border-foreground/10 bg-foreground/[0.04] text-foreground/80">
          <Layers3 className="size-4.5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[15px] font-semibold tracking-tight">Timeline di produzione</h2>
            <Badge variant="outline" className="font-mono text-[11.5px]">
              {version?.version_label || "v1.0"}
            </Badge>
            {execution.status === "completed" ? (
              <Badge variant="success">completata</Badge>
            ) : current ? (
              <Badge variant="warning">step {current.position} di {total}</Badge>
            ) : null}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted-foreground/70">
            <span className="inline-flex items-center gap-1">
              <Activity className="size-2.5 text-primary/70" />
              {completed}/{total} completati
            </span>
            <span className="inline-flex items-center gap-1">
              <Clock3 className="size-2.5" />
              {formatClock(liveElapsed)} dall&apos;avvio
            </span>
            <span className="inline-flex items-center gap-1">
              <Hourglass className="size-2.5" />
              target {formatCompactDuration(stats.estimated_total_seconds)} (Σ substep)
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                size="iconSm"
                variant="outline"
                onClick={() => void revertStep()}
                disabled={resetting}
                aria-label="Torna allo step precedente"
              >
                <Undo2 className="size-3.5" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>Torna allo step precedente</TooltipContent>
          </Tooltip>
          <div className="text-right">
            <div className="font-mono text-2xl font-semibold leading-none tracking-tight text-foreground">
              {stats.progress_pct}
              <span className="text-sm text-muted-foreground">%</span>
            </div>
            <div className="mt-0.5 text-[11.5px] text-muted-foreground">
              avanzamento
            </div>
          </div>
        </div>
      </div>

      <div className="border-b border-line px-4 py-3">
        <Progress value={stats.progress_pct} className="h-1.5" />
        <div className="mt-2 grid grid-cols-3 gap-2">
          <div className="rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-2">
            <div className="flex items-center gap-1 text-[11.5px] text-muted-foreground">
              <Clock3 className="size-2.5" />
              Trascorso
            </div>
            <div className="mt-0.5 font-mono text-[13px] text-foreground/85">
              {formatClock(liveElapsed)}
            </div>
          </div>
          <div className="rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-2">
            <div className="flex items-center gap-1 text-[11.5px] text-muted-foreground">
              <Flag className="size-2.5" />
              Fine stimata
            </div>
            <div className="mt-0.5 font-mono text-[13px] text-foreground/85">
              {execution.status === "completed" ? "—" : formatTime(eta.toISOString())}
            </div>
          </div>
          <div className="rounded-lg border border-line bg-foreground/[0.015] px-2.5 py-2">
            <div className="flex items-center gap-1 text-[11.5px] text-muted-foreground">
              <Hourglass className="size-2.5" />
              Residuo
            </div>
            <div className="mt-0.5 font-mono text-[13px] text-foreground/85">
              {formatCompactDuration(remaining)}
              {stats.optimized_saving_seconds ? (
                <span className="ml-1 text-[11.5px] text-success/80">
                  (−{formatCompactDuration(stats.optimized_saving_seconds)})
                </span>
              ) : null}
            </div>
          </div>
        </div>
      </div>

      {bundle.plan && execution.status !== "completed" ? (
        <SousChefPlan
          plan={bundle.plan}
          steps={steps}
          now={now}
          serverTime={bundle.server_time}
          busyStepId={actionBusy}
          onStart={(stepId, substepId) => void startTimer(stepId, substepId)}
          onPause={(stepId, substepId) => void pauseTimer(stepId, substepId)}
          onResume={(stepId, substepId) => void resumeTimer(stepId, substepId)}
          onStop={(stepId, substepId) => void stopTimer(stepId, substepId)}
        />
      ) : null}

      <div ref={listRef} className="scrollbar-thin flex-1 overflow-y-auto px-3 py-3 sm:px-4">
        {steps.map((step, index) => (
          <div
            key={step.id}
            ref={(element) => {
              stepRefs.current[step.id] = element;
            }}
          >
            <TimelineStep
              step={step}
              isPrimary={step.id === currentId}
              isLast={index === steps.length - 1}
              now={now}
              serverTime={bundle.server_time}
              busy={actionBusy === step.id}
              plannedStartSeconds={bundle.plan?.step_windows?.[step.id]?.start_seconds ?? null}
              onStart={(stepId, substepId) => void startTimer(stepId, substepId)}
              onStop={(stepId, substepId) => void stopTimer(stepId, substepId)}
              onPause={(stepId, substepId) => void pauseTimer(stepId, substepId)}
              onResume={(stepId, substepId) => void resumeTimer(stepId, substepId)}
              onReset={(stepId, substepId) => void resetTimer(stepId, substepId)}
              onAdjust={(stepId, delta, substepId) => void adjustTimer(stepId, delta, substepId)}
              onSkip={(stepId) => void skipStep(stepId)}
            />
          </div>
        ))}
      </div>

      <div className="border-t border-line px-4 py-2">
        <div className="flex items-center justify-between text-[11.5px] text-muted-foreground">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-1.5 rounded-full bg-primary/70" />
            Lo step corrente si espande automaticamente
          </span>
          <span className="font-mono">LOT {execution.lotto || "DEMO"}</span>
        </div>
      </div>
    </section>
  );
}
