"use client";

import { Loader2 } from "lucide-react";

import { AGENT_STATUS_DETAIL, AGENT_STATUS_LABEL, toolLabel } from "@/lib/format";
import { useHummyStore } from "@/store/useHummyStore";
import { cn } from "@/lib/utils";

export function AgentStatus({ compact = false }: { compact?: boolean }) {
  const agentState = useHummyStore((state) => state.agentState);
  const agentDetail = useHummyStore((state) => state.agentDetail);
  const toolActivity = useHummyStore((state) => state.toolActivity);

  const active = ["listening", "transcribing", "thinking", "executing", "responding"].includes(
    agentState,
  );
  const label =
    agentState === "executing" && toolActivity
      ? `Eseguo ${toolLabel(toolActivity.name)}`
      : AGENT_STATUS_LABEL[agentState];
  const detail =
    toolActivity?.state === "running"
      ? "Aggiorno database e timeline…"
      : toolActivity?.summary || agentDetail || AGENT_STATUS_DETAIL[agentState];

  const dotClass =
    agentState === "error"
      ? "bg-destructive"
      : agentState === "idle"
        ? "bg-success"
        : agentState === "listening"
          ? "bg-primary"
          : "bg-accent";

  return (
    <div
      className={cn(
        "flex items-center gap-2.5 rounded-lg border border-line bg-foreground/[0.025] px-3 py-2",
        compact && "border-0 bg-transparent px-0 py-0",
      )}
    >
      <span className="relative flex size-2.5 shrink-0 items-center justify-center">
        <span
          className={cn(
            "absolute inline-flex size-2.5 rounded-full opacity-40",
            dotClass,
            active && "animate-ping",
          )}
        />
        <span className={cn("relative inline-flex size-1.5 rounded-full", dotClass)} />
      </span>

      {active && agentState !== "listening" ? (
        <span className="flex h-3 items-end gap-[2px]">
          {[0, 1, 2, 3].map((index) => (
            <span
              key={index}
              className="w-[2px] origin-bottom rounded-full bg-primary/70 animate-equalize"
              style={{
                height: `${6 + index * 2}px`,
                animationDelay: `${index * -0.16}s`,
              }}
            />
          ))}
        </span>
      ) : null}

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "truncate text-[11px] font-medium",
              agentState === "error" ? "text-destructive" : "text-foreground",
            )}
          >
            {label}
          </span>
          {agentState === "executing" || agentState === "thinking" ? (
            <Loader2 className="size-3 animate-spin text-primary/70" />
          ) : null}
        </div>
        {!compact && detail ? (
          <p className="truncate text-[10px] text-muted-foreground/80">{detail}</p>
        ) : null}
      </div>

      {!compact && agentState === "idle" ? (
        <span className="hidden font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground/50 sm:inline">
          ready
        </span>
      ) : null}
    </div>
  );
}
