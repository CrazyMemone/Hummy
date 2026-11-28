"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type PttMode = "toggle" | "hold";

interface Options {
  onStart?: () => boolean | void;
  onStop?: () => void;
  keyCode?: string;
  mode?: PttMode;
  enabled?: boolean;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName.toLowerCase();
  return tag === "input" || tag === "textarea" || target.isContentEditable;
}

/**
 * Push-to-talk controller.
 *
 * `toggle` (default): press once to start transcription, press again to stop
 * and send the command. This is the laptop-friendly mode.
 * `hold`: hold the key/button while speaking (useful for a configured pedal).
 */
export function usePushToTalk({
  onStart,
  onStop,
  keyCode,
  mode = "toggle",
  enabled = true,
}: Options) {
  const [pressed, setPressed] = useState(false);
  const pressedRef = useRef(false);
  const code = keyCode || process.env.NEXT_PUBLIC_PTT_KEY || "F8";
  const interactionMode: PttMode =
    mode || (process.env.NEXT_PUBLIC_PTT_MODE as PttMode) || "toggle";

  const start = useCallback(() => {
    if (!enabled || pressedRef.current) return;
    pressedRef.current = true;
    setPressed(true);
    const accepted = onStart?.();
    if (accepted === false) {
      pressedRef.current = false;
      setPressed(false);
    }
  }, [enabled, onStart]);

  const stop = useCallback(() => {
    if (!pressedRef.current) return;
    pressedRef.current = false;
    setPressed(false);
    onStop?.();
  }, [onStop]);

  const cancel = useCallback(() => {
    pressedRef.current = false;
    setPressed(false);
  }, []);

  const toggle = useCallback(() => {
    if (pressedRef.current) stop();
    else start();
  }, [start, stop]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.code !== code || event.repeat) return;
      if (code === "Space" && isEditableTarget(event.target)) return;
      event.preventDefault();
      if (interactionMode === "toggle") toggle();
      else start();
    };

    const handleKeyUp = (event: KeyboardEvent) => {
      if (interactionMode !== "hold") return;
      if (event.code !== code) return;
      event.preventDefault();
      stop();
    };

    const handleBlur = () => {
      if (interactionMode === "hold") stop();
    };

    window.addEventListener("keydown", handleKeyDown);
    window.addEventListener("keyup", handleKeyUp);
    window.addEventListener("blur", handleBlur);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("keyup", handleKeyUp);
      window.removeEventListener("blur", handleBlur);
    };
  }, [code, interactionMode, start, stop, toggle]);

  return {
    pressed,
    start,
    stop,
    toggle,
    cancel,
    mode: interactionMode,
    keyLabel: code.replace("Key", "").replace("Digit", ""),
  };
}
