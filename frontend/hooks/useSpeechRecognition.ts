"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type SpeechRecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: any) => void) | null;
  onerror: ((event: any) => void) | null;
  onend: (() => void) | null;
};

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

interface Options {
  lang?: string;
  onFinal?: (transcript: string) => void;
}

/**
 * Browser-native streaming STT (Chrome/Edge). This is the zero-key demo path;
 * the backend also exposes an optional Deepgram endpoint for recorded audio.
 */
export function useSpeechRecognition({ lang = "it-IT", onFinal }: Options = {}) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const activeRef = useRef(false);
  const finalRef = useRef("");
  const interimRef = useRef("");
  const finalizedRef = useRef(false);
  const onFinalRef = useRef(onFinal);
  onFinalRef.current = onFinal;

  useEffect(() => {
    if (typeof window === "undefined") return;
    const ctor =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    setSupported(Boolean(ctor));
  }, []);

  const detach = useCallback(() => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    recognition.onresult = null;
    recognition.onerror = null;
    recognition.onend = null;
    try {
      recognition.abort();
    } catch {
      // no-op
    }
    recognitionRef.current = null;
  }, []);

  const finalize = useCallback(() => {
    if (finalizedRef.current) return;
    finalizedRef.current = true;
    activeRef.current = false;
    const text = (finalRef.current || interimRef.current).trim();
    setListening(false);
    if (text) {
      setTranscript(text);
      setInterim("");
      onFinalRef.current?.(text);
    }
  }, []);

  const start = useCallback(() => {
    if (typeof window === "undefined") return false;
    const ctor: SpeechRecognitionCtor | undefined =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!ctor) {
      setError("Riconoscimento vocale non supportato: usa Chrome o Edge oppure scrivi il comando.");
      return false;
    }

    activeRef.current = false;
    detach();
    finalRef.current = "";
    interimRef.current = "";
    finalizedRef.current = false;
    setError(null);
    setTranscript("");
    setInterim("");

    const recognition = new ctor();
    recognition.lang = lang;
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onresult = (event: any) => {
      let interimText = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const text = result[0]?.transcript ?? "";
        if (result.isFinal) {
          finalRef.current = `${finalRef.current} ${text}`.trim();
        } else {
          interimText = `${interimText} ${text}`.trim();
        }
      }
      interimRef.current = interimText;
      setInterim(interimText);
      setTranscript(`${finalRef.current} ${interimText}`.trim());
    };

    recognition.onerror = (event: any) => {
      if (event?.error === "no-speech" || event?.error === "aborted") return;
      setError(
        event?.error === "not-allowed"
          ? "Microfono non autorizzato: abilita il permesso nel browser."
          : `Errore microfono: ${event?.error ?? "sconosciuto"}`,
      );
      setListening(false);
      activeRef.current = false;
    };

    recognition.onend = () => {
      if (activeRef.current) {
        // Chrome can end after a short silence while the pedal is still held.
        try {
          recognition.start();
          return;
        } catch {
          // fall through and finalize
        }
      }
      finalize();
    };

    recognitionRef.current = recognition;
    activeRef.current = true;
    try {
      recognition.start();
      setListening(true);
      return true;
    } catch {
      activeRef.current = false;
      setError("Impossibile avviare il microfono.");
      return false;
    }
  }, [detach, finalize, lang]);

  const stop = useCallback(() => {
    activeRef.current = false;
    setListening(false);
    try {
      recognitionRef.current?.stop();
    } catch {
      finalize();
    }
  }, [finalize]);

  const reset = useCallback(() => {
    activeRef.current = false;
    detach();
    finalRef.current = "";
    interimRef.current = "";
    finalizedRef.current = false;
    setTranscript("");
    setInterim("");
    setListening(false);
  }, [detach]);

  useEffect(
    () => () => {
      activeRef.current = false;
      detach();
    },
    [detach],
  );

  return {
    supported,
    listening,
    transcript,
    interim,
    error,
    start,
    stop,
    reset,
  };
}
