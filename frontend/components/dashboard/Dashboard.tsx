"use client";

import { useEffect } from "react";
import { AlertTriangle, Loader2, RefreshCw, ServerOff } from "lucide-react";

import { Logo } from "@/components/brand/Logo";
import { ChatPanel } from "@/components/dashboard/ChatPanel";
import { HeaderBar } from "@/components/dashboard/HeaderBar";
import { PttBar } from "@/components/dashboard/PttBar";
import { TimelinePanel } from "@/components/dashboard/TimelinePanel";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { TooltipProvider } from "@/components/ui/tooltip";
import { API_BASE } from "@/lib/api";
import { useExecutionSocket } from "@/hooks/useExecutionSocket";
import { useHummyStore } from "@/store/useHummyStore";

function LoadingConsole() {
  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <div className="flex h-[68px] items-center justify-between border-b border-line px-6">
        <Logo />
        <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
          <Loader2 className="size-3.5 animate-spin text-primary" />
          Connessione alla cucina…
        </div>
      </div>
      <div className="mx-auto grid w-full max-w-[1800px] flex-1 gap-3 px-6 py-3 lg:grid-cols-[0.82fr_1.18fr]">
        <div className="flex flex-col gap-3 rounded-2xl border border-line bg-card/60 p-4">
          <div className="flex items-center gap-3">
            <Skeleton className="size-9 rounded-xl" />
            <div className="space-y-2">
              <Skeleton className="h-3 w-36" />
              <Skeleton className="h-2 w-24" />
            </div>
          </div>
          <div className="mt-6 space-y-3">
            <Skeleton className="ml-auto h-12 w-2/3 rounded-2xl" />
            <Skeleton className="h-20 w-4/5 rounded-2xl" />
            <Skeleton className="ml-auto h-10 w-1/2 rounded-2xl" />
            <Skeleton className="h-16 w-3/4 rounded-2xl" />
          </div>
        </div>
        <div className="flex flex-col gap-3 rounded-2xl border border-line bg-card/60 p-4">
          <Skeleton className="h-5 w-52" />
          <Skeleton className="h-2 w-full" />
          <div className="mt-3 space-y-2">
            {Array.from({ length: 6 }).map((_, index) => (
              <Skeleton key={index} className="h-[74px] w-full rounded-xl" />
            ))}
          </div>
        </div>
      </div>
      <div className="border-t border-line p-4">
        <Skeleton className="mx-auto h-16 max-w-[1720px] rounded-2xl" />
      </div>
    </div>
  );
}

function ErrorConsole({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="grid h-dvh place-items-center px-6">
      <div className="w-full max-w-md rounded-2xl border border-line bg-card p-6 shadow-2xl">
        <Logo />
        <div className="mt-6 flex items-start gap-3 rounded-xl border border-destructive/20 bg-destructive/[0.05] p-3">
          <ServerOff className="mt-0.5 size-4 shrink-0 text-destructive" />
          <div>
            <div className="text-sm font-medium text-foreground">Backend non raggiungibile</div>
            <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{message}</p>
          </div>
        </div>
        <div className="mt-4 rounded-xl border border-line bg-foreground/[0.025] p-3 font-mono text-[10px] leading-relaxed text-muted-foreground">
          <div className="text-muted-foreground/50"># avvia il backend</div>
          <div>cd backend</div>
          <div>.\.venv\Scripts\python -m uvicorn app.main:app --port 8000</div>
          <div className="mt-2 text-muted-foreground/50"># API attesa</div>
          <div>{API_BASE}</div>
        </div>
        <Button onClick={onRetry} className="mt-4 w-full gap-2">
          <RefreshCw className="size-4" />
          Riprova la connessione
        </Button>
        <p className="mt-3 flex items-center justify-center gap-1.5 text-[10px] text-muted-foreground/50">
          <AlertTriangle className="size-3" />
          Controlla anche il file .env e la chiave Supabase.
        </p>
      </div>
    </div>
  );
}

export function Dashboard() {
  const init = useHummyStore((state) => state.init);
  const refresh = useHummyStore((state) => state.refresh);
  const bundle = useHummyStore((state) => state.bundle);
  const loading = useHummyStore((state) => state.loading);
  const error = useHummyStore((state) => state.error);

  useExecutionSocket(bundle?.execution.id);

  useEffect(() => {
    void init();
  }, [init]);

  useEffect(() => {
    if (!bundle) return;
    const interval = setInterval(() => void refresh(), 8000);
    const onVisibility = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [bundle?.execution.id, refresh]);

  if (loading && !bundle) return <LoadingConsole />;
  if (error && !bundle) return <ErrorConsole message={error} onRetry={() => void init()} />;

  return (
    <TooltipProvider delayDuration={250}>
      <div className="flex h-dvh flex-col overflow-hidden">
        <HeaderBar />
        <main className="scrollbar-thin mx-auto flex min-h-0 w-full max-w-[1800px] flex-1 flex-col gap-3 overflow-y-auto px-3 py-3 lg:grid lg:grid-cols-[minmax(370px,0.82fr)_1.18fr] lg:overflow-hidden lg:px-6">
          <div className="flex h-[54vh] min-h-[430px] min-w-0 flex-col lg:h-full lg:min-h-0">
            <ChatPanel />
          </div>
          <div className="flex h-[74vh] min-h-[560px] min-w-0 flex-col lg:h-full lg:min-h-0">
            <TimelinePanel />
          </div>
        </main>
        <PttBar />
      </div>
    </TooltipProvider>
  );
}
