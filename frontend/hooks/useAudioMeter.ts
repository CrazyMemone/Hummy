"use client";

import { useEffect, useRef, useState } from "react";

/** Real microphone level for the PTT equalizer (Web Audio API). */
export function useAudioMeter(active: boolean) {
  const [level, setLevel] = useState(0);
  const [available, setAvailable] = useState(true);

  useEffect(() => {
    if (!active) {
      setLevel(0);
      return;
    }
    let cancelled = false;
    let raf = 0;
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;

    const run = async () => {
      try {
        if (!navigator.mediaDevices?.getUserMedia) {
          setAvailable(false);
          return;
        }
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        context = new AudioContext();
        const source = context.createMediaStreamSource(stream);
        const analyser = context.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.75;
        source.connect(analyser);
        const buffer = new Uint8Array(analyser.frequencyBinCount);
        let lastUpdate = 0;

        const tick = (now: number) => {
          if (cancelled) return;
          analyser.getByteTimeDomainData(buffer);
          let sum = 0;
          for (let index = 0; index < buffer.length; index += 1) {
            const normalized = (buffer[index] - 128) / 128;
            sum += normalized * normalized;
          }
          const rms = Math.sqrt(sum / buffer.length);
          if (now - lastUpdate > 70) {
            lastUpdate = now;
            setLevel((previous) => Math.max(rms * 5, previous * 0.72));
          }
          raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      } catch {
        setAvailable(false);
      }
    };

    void run();
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
      stream?.getTracks().forEach((track) => track.stop());
      void context?.close();
      setLevel(0);
    };
  }, [active]);

  return { level: Math.min(1, level), available };
}
