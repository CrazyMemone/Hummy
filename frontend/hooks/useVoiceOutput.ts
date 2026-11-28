"use client";

import { useEffect, useRef, useState } from "react";

import { useHummyStore } from "@/store/useHummyStore";

/** Optional voice output for a truly hands-free kitchen demo. */
export function useVoiceOutput() {
  const messages = useHummyStore((state) => state.messages);
  const enabled = useHummyStore((state) => state.voiceOutput);
  const [supported, setSupported] = useState(false);
  const lastSpoken = useRef<string | null>(null);
  const primed = useRef(false);

  useEffect(() => {
    setSupported(typeof window !== "undefined" && "speechSynthesis" in window);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    if (!enabled) {
      window.speechSynthesis.cancel();
      primed.current = false;
      return;
    }

    const assistantMessages = messages.filter((message) => message.role === "assistant");
    const latest = assistantMessages[assistantMessages.length - 1];
    if (!latest) return;

    if (!primed.current) {
      primed.current = true;
      lastSpoken.current = latest.id;
      return;
    }
    if (latest.id === lastSpoken.current) return;

    lastSpoken.current = latest.id;
    const utterance = new SpeechSynthesisUtterance(latest.content.slice(0, 600));
    utterance.lang = "it-IT";
    utterance.rate = 1.04;
    utterance.pitch = 0.98;
    const voices = window.speechSynthesis.getVoices();
    const italian = voices.find((voice) => voice.lang.toLowerCase().startsWith("it"));
    if (italian) utterance.voice = italian;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  }, [enabled, messages]);

  useEffect(
    () => () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    },
    [],
  );

  return supported;
}
