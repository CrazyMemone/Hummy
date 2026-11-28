"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AudioLines,
  CornerDownLeft,
  Loader2,
  Mic,
  Radio,
  Send,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAudioMeter } from "@/hooks/useAudioMeter";
import { useDeepgramCapture } from "@/hooks/useDeepgramCapture";
import { usePushToTalk } from "@/hooks/usePushToTalk";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { useHummyStore } from "@/store/useHummyStore";
import { cn } from "@/lib/utils";

export function PttBar() {
  const sending = useHummyStore((state) => state.sending);
  const agentState = useHummyStore((state) => state.agentState);
  const lastTranscript = useHummyStore((state) => state.lastTranscript);
  const sendCommand = useHummyStore((state) => state.sendCommand);
  const setTranscript = useHummyStore((state) => state.setTranscript);
  const setAgentState = useHummyStore((state) => state.setAgentState);
  const capabilities = useHummyStore((state) => state.capabilities);
  const [input, setInput] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const lastError = useRef<string | null>(null);

  const provider = capabilities?.stt?.provider ?? "webspeech";
  const sttLanguage = capabilities?.stt?.language ?? "it";

  const handleFinal = useCallback(
    (text: string) => {
      if (!text.trim()) {
        setAgentState("idle");
        return;
      }
      setTranscript(text);
      setAgentState("thinking");
      void sendCommand(text, "voice");
    },
    [sendCommand, setAgentState, setTranscript],
  );

  const speech = useSpeechRecognition({ onFinal: handleFinal });
  const deepgram = useDeepgramCapture({
    language: sttLanguage,
    onFinal: handleFinal,
  });

  const engineSupported =
    provider === "deepgram" ? deepgram.supported : speech.supported;

  const onStart = useCallback(() => {
    if (!engineSupported) {
      toast.error("Voce non disponibile", {
        description:
          provider === "deepgram"
            ? "Microfono o AudioWorklet non disponibili: usa Chrome/Edge o scrivi il comando."
            : "Usa Chrome/Edge oppure scrivi il comando nel campo di testo.",
      });
      inputRef.current?.focus();
      return false;
    }
    setAgentState("listening");
    if (provider === "deepgram") {
      void deepgram.start().then((started) => {
        if (!started) setAgentState("idle");
      });
      return true;
    }
    const started = speech.start();
    if (!started) {
      setAgentState("idle");
      return false;
    }
    return true;
  }, [deepgram.start, engineSupported, provider, setAgentState, speech.start]);

  const onStop = useCallback(() => {
    if (!engineSupported) {
      setAgentState("idle");
      return;
    }
    setAgentState("transcribing");
    if (provider === "deepgram") {
      deepgram.stop();
    } else {
      speech.stop();
    }
    setTimeout(() => {
      const state = useHummyStore.getState();
      if (state.agentState === "transcribing") state.setAgentState("idle");
    }, 3600);
  }, [deepgram.stop, engineSupported, provider, setAgentState, speech.stop]);

  const pttEnabled = !sending && agentState !== "transcribing";
  const { pressed, toggle, keyLabel, cancel } = usePushToTalk({
    onStart,
    onStop,
    enabled: pttEnabled,
  });
  const { level: browserLevel } = useAudioMeter(pressed && provider !== "deepgram");
  const level = provider === "deepgram" ? deepgram.level : browserLevel;
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [silentHint, setSilentHint] = useState(false);
  const levelRef = useRef(level);
  levelRef.current = level;

  useEffect(() => {
    if (!pressed) {
      setRecordingSeconds(0);
      setSilentHint(false);
      return;
    }
    const startedAt = Date.now();
    const tick = setInterval(() => {
      setRecordingSeconds(Math.floor((Date.now() - startedAt) / 1000));
      if (Date.now() - startedAt > 2800 && levelRef.current < 0.012) {
        setSilentHint(true);
      }
    }, 500);
    return () => clearInterval(tick);
  }, [pressed]);

  useEffect(() => {
    const message = provider === "deepgram" ? deepgram.error : speech.error;
    if (message && message !== lastError.current) {
      lastError.current = message;
      toast.error("Microfono", { description: message });
      setAgentState("idle");
    }
  }, [deepgram.error, provider, setAgentState, speech.error]);

  const submit = () => {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    setTranscript(text);
    void sendCommand(text, "text");
  };

  const engineTranscript = provider === "deepgram" ? deepgram.transcript : speech.transcript;
  const engineError = provider === "deepgram" ? deepgram.error : speech.error;

  useEffect(() => {
    if (pressed && engineError && agentState === "idle") {
      cancel();
    }
  }, [pressed, engineError, agentState, cancel]);

  const transcriptText = engineError
    ? `Microfono: ${engineError}`
    : pressed
      ? silentHint
        ? "Nessun audio rilevato: controlla il microfono o parla più vicino."
        : engineTranscript || "Parla ora… premi di nuovo per inviare."
      : agentState === "transcribing"
        ? engineTranscript
          ? `Trascrizione: “${engineTranscript}”`
          : "Trascrizione finale in corso…"
        : sending
          ? "Hummy sta elaborando il comando…"
          : lastTranscript
            ? `Ultimo comando: “${lastTranscript}”`
            : `Premi il pulsante o ${keyLabel} per parlare.`;

  const bars = [0.42, 0.72, 1, 0.78, 0.5];

  return (
    <div className="relative z-20 border-t border-line bg-background/75 backdrop-blur-xl">
      <div className="mx-auto max-w-[1800px] px-3 py-3 sm:px-6">
        <div className="flex flex-col gap-3 rounded-2xl border border-line bg-panel/95 p-2.5 shadow-[0_-20px_60px_-40px_rgba(0,0,0,1)] sm:flex-row sm:items-center sm:gap-4 sm:p-3">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <div className="relative shrink-0">
              {pressed ? (
                <>
                  <span className="absolute inset-0 -m-1 animate-ping rounded-full border border-primary/25" />
                  <span className="absolute inset-0 -m-2.5 rounded-full border border-primary/10" />
                </>
              ) : null}
              <button
                type="button"
                aria-label={pressed ? "Ferma e invia il comando" : "Avvia registrazione vocale"}
                aria-pressed={pressed}
                onClick={() => {
                  if (!engineSupported) {
                    toast.error("Voce non disponibile", {
                      description: "Usa Chrome/Edge oppure scrivi il comando nel campo di testo.",
                    });
                    inputRef.current?.focus();
                    return;
                  }
                  toggle();
                }}
                onContextMenu={(event) => event.preventDefault()}
                className={cn(
                  "relative grid size-[54px] touch-none select-none place-items-center rounded-full border transition-all duration-200",
                  pressed
                    ? "scale-105 border-primary bg-primary text-primary-foreground shadow-[0_0_40px_-8px_rgba(184,118,12,0.55)]"
                    : "border-primary/30 bg-primary/[0.09] text-primary hover:border-primary/50 hover:bg-primary/[0.14]",
                )}
              >
                {pressed ? <AudioLines className="size-6" /> : <Mic className="size-6" />}

                <span className="absolute -bottom-1 left-1/2 flex -translate-x-1/2 items-end gap-[3px]">
                  {bars.map((factor, index) => (
                    <span
                      key={index}
                      className={cn(
                        "w-[2.5px] rounded-full transition-all duration-75",
                        pressed ? "bg-primary-foreground/80" : "bg-primary/50",
                      )}
                      style={{
                        height: `${Math.max(3, 3 + level * factor * 12)}px`,
                      }}
                    />
                  ))}
                </span>
              </button>
            </div>

            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={cn(
                    "text-[9px] font-medium uppercase tracking-[0.18em]",
                    pressed ? "text-primary" : "text-muted-foreground/55",
                  )}
                >
                  {pressed
                    ? `Registrazione · ${String(Math.floor(recordingSeconds / 60)).padStart(2, "0")}:${String(recordingSeconds % 60).padStart(2, "0")}`
                    : sending
                      ? "Elaborazione"
                      : "Push-to-talk"}
                </span>
                <kbd className="rounded border border-foreground/10 bg-foreground/[0.05] px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">
                  {keyLabel}
                </kbd>
                <span
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 text-[8px] font-medium uppercase tracking-[0.12em]",
                    provider === "deepgram"
                      ? "border-success/25 bg-success/[0.08] text-success"
                      : "border-foreground/10 bg-foreground/[0.03] text-muted-foreground/70",
                  )}
                  title={
                    provider === "deepgram"
                      ? "Deepgram streaming 16 kHz mono"
                      : "Web Speech API del browser"
                  }
                >
                  <Radio className="size-2" />
                  {provider === "deepgram"
                    ? `Deepgram · ${sttLanguage.toUpperCase()}`
                    : "Web Speech"}
                </span>
                {!engineSupported ? (
                  <span className="hidden text-[9px] text-destructive/80 sm:inline">
                    voce non supportata
                  </span>
                ) : null}
              </div>
              <p
                aria-live="polite"
                className={cn(
                  "mt-1 truncate text-[12px] leading-tight",
                  engineError
                    ? "text-destructive"
                    : pressed
                      ? "text-foreground"
                      : "text-muted-foreground/75",
                )}
              >
                {transcriptText}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 sm:w-[40%] sm:min-w-[320px]">
            <div className="relative min-w-0 flex-1">
              <Input
                ref={inputRef}
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    submit();
                  }
                }}
                disabled={sending}
                placeholder="Scrivi un comando per Hummy…"
                className="h-10 border-line bg-foreground/[0.03] pr-9 text-[12px] placeholder:text-muted-foreground/45 focus-visible:border-primary/40"
              />
              <span className="pointer-events-none absolute right-2.5 top-1/2 hidden -translate-y-1/2 items-center gap-0.5 text-muted-foreground/35 sm:flex">
                <CornerDownLeft className="size-3" />
              </span>
            </div>
            <Button
              size="icon"
              onClick={submit}
              disabled={!input.trim() || sending}
              aria-label="Invia comando"
              className="size-10 shrink-0"
            >
              {sending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
            </Button>
          </div>
        </div>

        <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 px-1 text-[9px] text-muted-foreground/45">
          <span className="inline-flex items-center gap-1.5">
            <Sparkles className="size-2.5 text-primary/60" />
            DeepSeek V4.1 Flash · RAG su Supabase pgvector · tool calling
          </span>
          <span className="hidden items-center gap-2 sm:flex">
            <span
              className={cn(
                "size-1.5 rounded-full",
                agentState === "idle" ? "bg-success" : "bg-primary animate-soft-pulse",
              )}
            />
            {agentState === "idle" ? "Sistema pronto" : "Agente attivo"}
            <span className="text-muted-foreground/25">·</span>
            Toggle voce <span className="font-mono text-foreground/60">{keyLabel}</span>
          </span>
        </div>
      </div>
    </div>
  );
}
