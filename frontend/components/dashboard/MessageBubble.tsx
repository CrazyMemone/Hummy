"use client";

import { Check, ChefHat, Sparkles, TriangleAlert, Wrench } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { formatTime, toolLabel } from "@/lib/format";
import type { ChatMessage } from "@/lib/types";
import { cn } from "@/lib/utils";

function ToolChips({ message }: { message: ChatMessage }) {
  const traces = message.tool_trace || [];
  if (!traces.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-1.5">
      {traces.map((trace, index) => (
        <span
          key={`${trace.name}-${index}`}
          className={cn(
            "inline-flex max-w-full items-center gap-1.5 rounded-md border px-2 py-1 text-[10px]",
            trace.ok
              ? "border-success/20 bg-success/[0.055] text-success/90"
              : "border-destructive/25 bg-destructive/[0.06] text-destructive",
          )}
          title={trace.summary}
        >
          {trace.ok ? <Check className="size-2.5 shrink-0" /> : <TriangleAlert className="size-2.5 shrink-0" />}
          <span className="font-medium">{toolLabel(trace.name)}</span>
          <span className="truncate text-muted-foreground/80">{trace.summary}</span>
          {trace.duration_ms ? (
            <span className="ml-0.5 shrink-0 font-mono text-[9px] text-muted-foreground/60">
              {trace.duration_ms}ms
            </span>
          ) : null}
        </span>
      ))}
    </div>
  );
}

export function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  const isSystem = message.role === "system";

  if (isSystem) {
    return (
      <div className="flex justify-center py-1">
        <div className="flex max-w-[90%] items-center gap-2 rounded-full border border-destructive/20 bg-destructive/[0.05] px-3 py-1.5 text-[10px] text-destructive/90">
          <TriangleAlert className="size-3" />
          <span>{message.content}</span>
        </div>
      </div>
    );
  }

  return (
    <div className={cn("flex w-full gap-2.5", isUser ? "justify-end" : "justify-start")}>
      {!isUser && (
        <div className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg border border-primary/20 bg-primary/[0.08] text-primary">
          <ChefHat className="size-3.5" />
        </div>
      )}

      <div className={cn("max-w-[86%] sm:max-w-[82%]", isUser && "flex flex-col items-end")}>
        {!isUser && (
          <div className="mb-1 flex items-center gap-1.5 pl-0.5">
            <span className="text-[10px] font-medium text-foreground/90">Hummy</span>
            <span className="text-[9px] text-muted-foreground/60">{formatTime(message.created_at)}</span>
            {message.meta?.engine === "fallback" ? (
              <Badge variant="outline" className="h-4 px-1.5 text-[8px]">
                fallback
              </Badge>
            ) : null}
          </div>
        )}

        <div
          className={cn(
            "rounded-2xl border px-3.5 py-2.5 text-[13px] leading-relaxed",
            isUser
              ? "rounded-br-md border-primary/20 bg-primary/[0.105] text-foreground"
              : "rounded-bl-md border-line bg-foreground/[0.025] text-foreground/90",
          )}
        >
          <div className="whitespace-pre-line">{message.content}</div>
          <ToolChips message={message} />
        </div>

        <div
          className={cn(
            "mt-1 flex items-center gap-1.5 px-1 text-[9px] text-muted-foreground/55",
            isUser && "flex-row-reverse",
          )}
        >
          <span>{formatTime(message.created_at)}</span>
          {!isUser && message.meta ? (
            <>
              <span className="text-muted-foreground/30">·</span>
              <span className="inline-flex items-center gap-1">
                <Sparkles className="size-2.5" />
                {message.meta.model || "DeepSeek"}
              </span>
              {message.meta.latency_ms ? (
                <>
                  <span className="text-muted-foreground/30">·</span>
                  <span className="font-mono">{(message.meta.latency_ms / 1000).toFixed(1)}s</span>
                </>
              ) : null}
            </>
          ) : null}
          {isUser ? <span>Tu</span> : null}
        </div>
      </div>

      {isUser && (
        <div className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-lg border border-foreground/10 bg-foreground/[0.05] text-[10px] font-semibold text-foreground/80">
          TU
        </div>
      )}
    </div>
  );
}
