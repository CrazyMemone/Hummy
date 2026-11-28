"use client";

import { useEffect, useRef } from "react";
import {
  ArrowUpRight,
  BrainCircuit,
  CheckCircle2,
  ChefHat,
  Database,
  History,
  Layers3,
  Loader2,
  Sheet,
  Timer,
} from "lucide-react";

import { AgentStatus } from "@/components/dashboard/AgentStatus";
import { MessageBubble } from "@/components/dashboard/MessageBubble";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useHummyStore } from "@/store/useHummyStore";
import { cn } from "@/lib/utils";

const SUGGESTIONS = [
  {
    icon: Timer,
    label: "Quanto dura la cottura del riso?",
    text: "Quanto dura la cottura del riso e che macchinario serve?",
  },
  {
    icon: BrainCircuit,
    label: "Avvia il timer del curry",
    text: "Avvia il timer per lo step 4, Curry preparation",
  },
  {
    icon: CheckCircle2,
    label: "Ho completato questo step",
    text: "Ho completato questo step",
  },
  {
    icon: Sheet,
    label: "Sincronizza su Sheets",
    text: "Sincronizza questa esecuzione su Google Sheets",
  },
];

const QUICK_START = [
  {
    icon: Timer,
    title: "Tempi e procedure",
    description: "“Quanto dura la cottura del riso?”",
    text: "Quanto dura la cottura del riso e che macchinario serve?",
  },
  {
    icon: BrainCircuit,
    title: "Timer operativi",
    description: "“Avvia il timer per il curry”",
    text: "Avvia il timer per lo step 4, Curry preparation",
  },
  {
    icon: History,
    title: "Ricetta che impara",
    description: "“Aggiorna le medie dei tempi”",
    text: "Aggiorna la ricetta con la media dei tempi degli step completati",
  },
];

function QuickStart({ onPick }: { onPick: (text: string) => void }) {
  return (
    <div className="mt-2 rounded-xl border border-line bg-foreground/[0.015] p-3">
      <div className="flex items-center gap-2">
        <Layers3 className="size-3 text-primary/70" />
        <span className="text-[9px] font-medium uppercase tracking-[0.18em] text-muted-foreground/60">
          Cosa puoi chiedermi
        </span>
      </div>
      <div className="mt-2 space-y-1">
        {QUICK_START.map((item) => (
          <button
            key={item.title}
            type="button"
            onClick={() => onPick(item.text)}
            className="group flex w-full items-center gap-2.5 rounded-lg border border-transparent px-2 py-2 text-left transition hover:border-line hover:bg-foreground/[0.04]"
          >
            <span className="grid size-7 shrink-0 place-items-center rounded-md border border-primary/15 bg-primary/[0.06] text-primary/80">
              <item.icon className="size-3.5" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-[11px] font-medium text-foreground/90">{item.title}</span>
              <span className="block truncate text-[10px] text-muted-foreground/60">
                {item.description}
              </span>
            </span>
            <ArrowUpRight className="size-3 shrink-0 text-muted-foreground/25 transition group-hover:text-primary/60" />
          </button>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line pt-2 text-[9px] text-muted-foreground/45">
        <span>8 step · 10 ingredienti</span>
        <span>20 chunk RAG</span>
        <span>1 lotto attivo</span>
      </div>
    </div>
  );
}

export function ChatPanel() {
  const messages = useHummyStore((state) => state.messages);
  const sending = useHummyStore((state) => state.sending);
  const agentState = useHummyStore((state) => state.agentState);
  const toolActivity = useHummyStore((state) => state.toolActivity);
  const sendCommand = useHummyStore((state) => state.sendCommand);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    if (messages.length <= 1) {
      element.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  }, [messages.length, sending, agentState, toolActivity?.state]);

  return (
    <section className="flex min-h-0 flex-col overflow-hidden rounded-2xl border border-line bg-panel/90 shadow-[0_30px_80px_-50px_rgba(0,0,0,1)]">
      <div className="flex items-center gap-3 border-b border-line px-4 py-3">
        <div className="relative grid size-9 shrink-0 place-items-center rounded-xl border border-primary/25 bg-gradient-to-br from-primary/[0.16] to-transparent text-primary">
          <ChefHat className="size-4.5" />
          <span className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full border-2 border-panel bg-success" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h2 className="text-[13px] font-semibold tracking-tight">Sous-chef Hummy</h2>
            <Badge variant="success" className="h-4 px-1.5 text-[8px] uppercase tracking-wider">
              online
            </Badge>
          </div>
          <div className="mt-0.5 flex items-center gap-1.5 text-[9px] text-muted-foreground/70">
            <span className="inline-flex items-center gap-1">
              <BrainCircuit className="size-2.5" />
              DeepSeek V4.1 Flash
            </span>
            <span className="text-muted-foreground/25">·</span>
            <span className="inline-flex items-center gap-1">
              <Database className="size-2.5" />
              RAG pgvector
            </span>
          </div>
        </div>
        <div className="hidden text-right sm:block">
          <div className="font-mono text-[10px] text-muted-foreground/60">CONTEXT</div>
          <div className="text-[10px] text-muted-foreground">
            {messages.length} {messages.length === 1 ? "messaggio" : "messaggi"}
          </div>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="scrollbar-thin flex-1 space-y-4 overflow-y-auto px-3.5 py-4 sm:px-4"
      >
        {messages.length === 0 ? (
          <div className="flex h-full min-h-[180px] flex-col items-center justify-center text-center">
            <div className="grid size-12 place-items-center rounded-2xl border border-primary/20 bg-primary/[0.07] text-primary">
              <ChefHat className="size-6" />
            </div>
            <p className="mt-3 font-display text-lg">Pronto in cucina.</p>
            <p className="mt-1 max-w-[260px] text-xs text-muted-foreground">
              Chiedi un tempo, avvia un timer o sincronizza il lotto. Puoi parlare con il pedale.
            </p>
          </div>
        ) : (
          messages.map((message) => <MessageBubble key={message.id} message={message} />)
        )}

        {messages.length <= 1 ? (
          <QuickStart onPick={(text) => void sendCommand(text, "text")} />
        ) : null}

        {(sending || agentState === "thinking" || agentState === "executing") && (
          <div className="flex items-center gap-2.5 pl-0.5">
            <div className="grid size-7 place-items-center rounded-lg border border-primary/20 bg-primary/[0.08] text-primary">
              <Loader2 className="size-3.5 animate-spin" />
            </div>
            <div className="flex items-center gap-2 rounded-xl border border-line bg-foreground/[0.025] px-3 py-2">
              <span className="flex gap-1">
                {[0, 1, 2].map((index) => (
                  <span
                    key={index}
                    className="size-1.5 animate-bounce rounded-full bg-primary/60"
                    style={{ animationDelay: `${index * 120}ms` }}
                  />
                ))}
              </span>
              <span className="text-[10px] text-muted-foreground">
                {toolActivity?.state === "running"
                  ? `Eseguo ${toolActivity.name}`
                  : "Recupero contesto e ricetta…"}
              </span>
            </div>
          </div>
        )}
      </div>

      <div className="border-t border-line px-3.5 py-2.5 sm:px-4">
        {messages.length > 1 ? (
        <div className="mb-2 flex flex-wrap gap-1.5">
          {SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion.label}
              type="button"
              onClick={() => void sendCommand(suggestion.text, "text")}
              disabled={sending}
              className={cn(
                "group inline-flex items-center gap-1.5 rounded-full border border-line bg-foreground/[0.025] px-2.5 py-1 text-[10px] text-muted-foreground transition",
                "hover:border-primary/25 hover:bg-primary/[0.06] hover:text-foreground disabled:opacity-50",
              )}
            >
              <suggestion.icon className="size-2.5 text-primary/70" />
              {suggestion.label}
              <ArrowUpRight className="size-2.5 opacity-0 transition group-hover:opacity-60" />
            </button>
          ))}
        </div>
        ) : null}
        <AgentStatus />
      </div>
    </section>
  );
}
