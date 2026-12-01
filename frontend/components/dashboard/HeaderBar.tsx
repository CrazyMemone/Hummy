"use client";

import { useState } from "react";
import {
  ChefHat,
  Loader2,
  RefreshCw,
  RotateCcw,
  Sheet,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
} from "lucide-react";

import { Logo } from "@/components/brand/Logo";
import { ThemeToggle } from "@/components/dashboard/ThemeToggle";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatGrams } from "@/lib/format";
import { useHummyStore } from "@/store/useHummyStore";
import { useVoiceOutput } from "@/hooks/useVoiceOutput";

export function HeaderBar() {
  const bundle = useHummyStore((state) => state.bundle);
  const wsConnected = useHummyStore((state) => state.wsConnected);
  const syncSheets = useHummyStore((state) => state.syncSheets);
  const syncing = useHummyStore((state) => state.syncing);
  const resetDemo = useHummyStore((state) => state.resetDemo);
  const restartExecution = useHummyStore((state) => state.restartExecution);
  const resetting = useHummyStore((state) => state.resetting);
  const restarting = useHummyStore((state) => state.restarting);
  const voiceOutput = useHummyStore((state) => state.voiceOutput);
  const setVoiceOutput = useHummyStore((state) => state.setVoiceOutput);
  const voiceSupported = useVoiceOutput();
  const [resetOpen, setResetOpen] = useState(false);

  const pttKey = (process.env.NEXT_PUBLIC_PTT_KEY || "F8").replace("Key", "");

  if (!bundle) return null;
  const { recipe, execution, stats } = bundle;

  return (
    <TooltipProvider delayDuration={250}>
      <header className="relative z-30 bg-brand text-brand-foreground">
        <div className="mx-auto flex h-[68px] max-w-[1800px] items-center gap-4 px-4 sm:px-6">
          <Logo tone="onBrand" />

          <div className="mx-1 hidden h-9 w-px bg-white/20 lg:block" />

          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="hidden rounded-sm bg-white/12 px-1.5 py-0.5 font-mono text-[12px] font-semibold text-white sm:inline-flex">
                {recipe.cooki_recipe_id || "R04"}
              </span>
              <h1 className="truncate text-lg font-bold tracking-[-0.01em] text-white sm:text-[21px]">
                {recipe.name}
              </h1>
              <span className="hidden rounded-sm border border-white/25 px-2 py-[3px] font-mono text-[12px] text-white/85 sm:inline-flex">
                {execution.lotto || "LOT-DEMO"}
              </span>
              <span className="hidden rounded-sm bg-signal px-2 py-[3px] text-[12px] font-bold text-signal-foreground md:inline-flex">
                {stats.progress_pct}% completato
              </span>
            </div>
            <div className="mt-0.5 flex items-center gap-3 text-[12.5px] text-white/75">
              <span className="hidden items-center gap-1 sm:flex">
                <ChefHat className="size-3" />
                Batch {formatGrams(execution.batch_size_total)}
              </span>
              <span className="hidden md:inline">Porzione {formatGrams(recipe.default_portion_g)}</span>
              <span className="hidden lg:inline">Resa {formatGrams(recipe.default_yield_g)}</span>
              <span className="hidden xl:inline">
                {stats.completed_steps}/{stats.total_steps} step
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2">
            <Tooltip>
              <TooltipTrigger asChild>
                <div
                  className={`hidden items-center gap-1.5 rounded-sm px-2.5 py-1 text-[12px] font-semibold sm:flex ${
                    wsConnected
                      ? "bg-white/12 text-white"
                      : "bg-destructive text-white"
                  }`}
                >
                  {wsConnected ? <Wifi className="size-3" /> : <WifiOff className="size-3" />}
                  {wsConnected ? "Live" : "Offline"}
                </div>
              </TooltipTrigger>
              <TooltipContent>
                {wsConnected ? "WebSocket realtime connesso" : "WebSocket disconnesso · polling attivo"}
              </TooltipContent>
            </Tooltip>

            <ThemeToggle />

            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  variant="ghost"
                  size="iconSm"
                  className={
                    voiceOutput
                      ? "text-signal hover:bg-white/10 hover:text-signal"
                      : "text-white/75 hover:bg-white/10 hover:text-white"
                  }
                  onClick={() => setVoiceOutput(!voiceOutput)}
                  aria-label="Attiva risposta vocale"
                >
                  {voiceOutput ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}
                </Button>
              </TooltipTrigger>
              <TooltipContent>
                {voiceSupported
                  ? voiceOutput
                    ? "Risposta vocale attiva"
                    : "Leggi le risposte ad alta voce"
                  : "Sintesi vocale non supportata dal browser"}
              </TooltipContent>
            </Tooltip>

            <Button
              variant="outline"
              size="sm"
              onClick={() => void syncSheets()}
              disabled={syncing}
              className="hidden gap-1.5 border-white/30 text-white hover:border-white/50 hover:bg-white/10 sm:inline-flex"
            >
              {syncing ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Sheet className="size-3.5" />
              )}
              <span className="hidden md:inline">Sync Sheets</span>
            </Button>

            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  variant="ghost"
                  size="iconSm"
                  onClick={() => setResetOpen(true)}
                  className="text-white/75 hover:bg-white/10 hover:text-white"
                  aria-label="Ripristina demo"
                >
                  <RotateCcw className="size-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent>Ripristina la demo allo step 4</TooltipContent>
            </Tooltip>

            <div className="ml-0.5 hidden items-center gap-1.5 rounded-sm border border-white/25 px-2 py-1 sm:flex">
              <span className="text-[12px] text-white/75">Parla</span>
              <kbd className="rounded-sm bg-white px-1.5 py-0.5 font-mono text-[12px] font-bold text-brand">
                {pttKey}
              </kbd>
            </div>
          </div>
        </div>
      </header>

      <Dialog open={resetOpen} onOpenChange={setResetOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Ripristinare la demo?</DialogTitle>
            <DialogDescription>
              “Ripristina demo” torna allo step 4 con i primi tre step completati, chat pulita e
              versioni di prova rimosse. “Ricomincia da capo” azzera tutti gli step e riparte
              dallo step 1, mantenendo chat e ricetta.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <DialogClose asChild>
              <Button variant="ghost">Annulla</Button>
            </DialogClose>
            <Button
              variant="outline"
              onClick={() => {
                setResetOpen(false);
                void restartExecution();
              }}
              disabled={resetting || restarting}
            >
              {restarting ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
              Ricomincia da capo
            </Button>
            <Button
              onClick={() => {
                setResetOpen(false);
                void resetDemo();
              }}
              disabled={resetting || restarting}
            >
              {resetting ? <Loader2 className="size-4 animate-spin" /> : <RotateCcw className="size-4" />}
              Ripristina demo
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </TooltipProvider>
  );
}
