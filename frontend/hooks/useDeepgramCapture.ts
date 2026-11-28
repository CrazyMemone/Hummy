"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { WS_BASE } from "@/lib/api";

interface Options {
  language?: string;
  onFinal?: (transcript: string) => void;
}

interface DeepgramEvent {
  type: "ready" | "partial" | "final" | "utterance_end" | "metadata" | "error";
  transcript?: string;
  message?: string;
  code?: string;
  sample_rate?: number;
}

/**
 * Deepgram streaming STT through the FastAPI proxy.
 *
 * The browser captures microphone audio, converts it to 16 kHz mono Int16 PCM
 * and streams it to `/ws/stt`. On pedal release it sends `finalize`; the final
 * transcript is returned and automatically forwarded to the agent by PttBar.
 */
export function useDeepgramCapture({ language = "it", onFinal }: Options = {}) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(0);

  const socketRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const nodeRef = useRef<AudioNode | null>(null);
  const muteRef = useRef<GainNode | null>(null);
  const finalRef = useRef("");
  const partialRef = useRef("");
  const listeningRef = useRef(false);
  const stoppingRef = useRef(false);
  const finalizedRef = useRef(false);
  const finalizeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stopTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const levelTimer = useRef(0);
  const onFinalRef = useRef(onFinal);
  onFinalRef.current = onFinal;

  useEffect(() => {
    if (typeof window === "undefined") return;
    setSupported(
      Boolean(navigator.mediaDevices?.getUserMedia) &&
        Boolean(window.AudioContext || (window as any).webkitAudioContext),
    );
  }, []);

  const clearTimers = useCallback(() => {
    if (finalizeTimer.current) clearTimeout(finalizeTimer.current);
    if (stopTimer.current) clearTimeout(stopTimer.current);
    finalizeTimer.current = null;
    stopTimer.current = null;
  }, []);

  const closeSocket = useCallback(() => {
    const socket = socketRef.current;
    socketRef.current = null;
    if (!socket) return;
    socket.onopen = null;
    socket.onmessage = null;
    socket.onerror = null;
    socket.onclose = null;
    try {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "close" }));
      }
      socket.close();
    } catch {
      // no-op
    }
  }, []);

  const stopAudio = useCallback(() => {
    try {
      nodeRef.current?.disconnect();
      sourceRef.current?.disconnect();
      muteRef.current?.disconnect();
    } catch {
      // no-op
    }
    nodeRef.current = null;
    sourceRef.current = null;
    muteRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    const context = contextRef.current;
    contextRef.current = null;
    if (context && context.state !== "closed") {
      void context.close();
    }
  }, []);

  const finalize = useCallback(() => {
    if (finalizedRef.current) return;
    finalizedRef.current = true;
    clearTimers();
    listeningRef.current = false;
    stoppingRef.current = false;
    setListening(false);
    const text = (finalRef.current || partialRef.current).trim();
    setTranscript(text);
    setInterim("");
    setLevel(0);
    stopAudio();
    closeSocket();
    if (text) onFinalRef.current?.(text);
  }, [clearTimers, closeSocket, stopAudio]);

  const scheduleFinalize = useCallback(
    (delay = 450) => {
      if (!stoppingRef.current) return;
      if (finalizeTimer.current) clearTimeout(finalizeTimer.current);
      finalizeTimer.current = setTimeout(finalize, delay);
    },
    [finalize],
  );

  const handleMessage = useCallback(
    (event: MessageEvent) => {
      let payload: DeepgramEvent;
      try {
        payload = JSON.parse(event.data);
      } catch {
        return;
      }
      if (payload.type === "partial") {
        partialRef.current = (payload.transcript || "").trim();
        setInterim(partialRef.current);
        setTranscript(`${finalRef.current} ${partialRef.current}`.trim());
        return;
      }
      if (payload.type === "final") {
        const part = (payload.transcript || "").trim();
        if (part) {
          finalRef.current = `${finalRef.current} ${part}`.trim();
          setTranscript(finalRef.current);
        }
        partialRef.current = "";
        setInterim("");
        if (stoppingRef.current) scheduleFinalize(450);
        return;
      }
      if (payload.type === "utterance_end") {
        if (stoppingRef.current) scheduleFinalize(250);
        return;
      }
      if (payload.type === "error") {
        setError(payload.message || "Errore Deepgram");
        setListening(false);
        listeningRef.current = false;
        stoppingRef.current = true;
        stopAudio();
        scheduleFinalize(50);
        return;
      }
      if (payload.type === "ready") {
        setError(null);
      }
    },
    [scheduleFinalize, stopAudio],
  );

  const sendSamples = useCallback((samples: Float32Array, inputRate: number) => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;

    let sum = 0;
    for (let index = 0; index < samples.length; index += 1) {
      sum += samples[index] * samples[index];
    }
    const rms = Math.sqrt(sum / samples.length);
    const now = performance.now();
    if (now - levelTimer.current > 70) {
      levelTimer.current = now;
      setLevel((previous) => Math.max(Math.min(1, rms * 5), previous * 0.72));
    }

    const targetRate = 16000;
    let source = samples;
    if (inputRate !== targetRate) {
      const ratio = inputRate / targetRate;
      const length = Math.floor(samples.length / ratio);
      const resampled = new Float32Array(length);
      for (let index = 0; index < length; index += 1) {
        const position = index * ratio;
        const left = Math.floor(position);
        const right = Math.min(left + 1, samples.length - 1);
        const fraction = position - left;
        resampled[index] = samples[left] * (1 - fraction) + samples[right] * fraction;
      }
      source = resampled;
    }

    const pcm = new Int16Array(source.length);
    for (let index = 0; index < source.length; index += 1) {
      const clamped = Math.max(-1, Math.min(1, source[index]));
      pcm[index] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }
    socket.send(pcm.buffer);
  }, []);

  const start = useCallback(async () => {
    if (listeningRef.current || stoppingRef.current) return false;
    if (!supported) {
      setError("Microfono non supportato da questo browser.");
      return false;
    }
    clearTimers();
    closeSocket();
    finalRef.current = "";
    partialRef.current = "";
    finalizedRef.current = false;
    stoppingRef.current = false;
    setError(null);
    setTranscript("");
    setInterim("");
    setLevel(0);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;

      const socket = new WebSocket(`${WS_BASE}/ws/stt`);
      socket.binaryType = "arraybuffer";
      socketRef.current = socket;
      await new Promise<void>((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error("Timeout connessione STT")), 6000);
        socket.onopen = () => {
          clearTimeout(timeout);
          resolve();
        };
        socket.onerror = () => {
          clearTimeout(timeout);
          reject(new Error("Connessione STT non riuscita"));
        };
      });
      await new Promise<void>((resolve, reject) => {
        const timeout = setTimeout(
          () => reject(new Error("Deepgram non ha confermato la connessione")),
          6000,
        );
        const onReady = (event: MessageEvent) => {
          try {
            const payload = JSON.parse(event.data) as DeepgramEvent;
            if (payload.type === "ready") {
              clearTimeout(timeout);
              socket.removeEventListener("message", onReady);
              resolve();
            } else if (payload.type === "error") {
              clearTimeout(timeout);
              socket.removeEventListener("message", onReady);
              reject(new Error(payload.message || "Deepgram non disponibile"));
            }
          } catch {
            // Ignore malformed frames while waiting for ready.
          }
        };
        socket.addEventListener("message", onReady);
      });
      socket.onmessage = handleMessage;
      socket.onerror = () => setError("Errore di rete durante la trascrizione.");
      socket.onclose = () => {
        listeningRef.current = false;
        setListening(false);
        if (!finalizedRef.current) {
          stoppingRef.current = true;
          stopAudio();
          scheduleFinalize(50);
        }
      };

      const AudioContextCtor =
        window.AudioContext || (window as any).webkitAudioContext;
      let context: AudioContext;
      try {
        context = new AudioContextCtor({ sampleRate: 16000 });
      } catch {
        context = new AudioContextCtor();
      }
      contextRef.current = context;
      if (context.state === "suspended") await context.resume();

      const source = context.createMediaStreamSource(stream);
      sourceRef.current = source;
      const mute = context.createGain();
      mute.gain.value = 0;
      muteRef.current = mute;

      let node: AudioNode;
      try {
        await context.audioWorklet.addModule("/pcm-worklet.js");
        const worklet = new AudioWorkletNode(context, "pcm-capture");
        worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
          sendSamples(new Float32Array(event.data), context.sampleRate);
        };
        node = worklet;
      } catch {
        const processor = context.createScriptProcessor(4096, 1, 1);
        processor.onaudioprocess = (event) => {
          sendSamples(event.inputBuffer.getChannelData(0), context.sampleRate);
        };
        node = processor;
      }
      nodeRef.current = node;
      source.connect(node);
      node.connect(mute);
      mute.connect(context.destination);

      listeningRef.current = true;
      setListening(true);
      return true;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Impossibile avviare il microfono.");
      listeningRef.current = false;
      setListening(false);
      stopAudio();
      closeSocket();
      return false;
    }
  }, [
    clearTimers,
    closeSocket,
    handleMessage,
    scheduleFinalize,
    sendSamples,
    stopAudio,
    supported,
  ]);

  const stop = useCallback(() => {
    if (!listeningRef.current && !stoppingRef.current) {
      finalize();
      return;
    }
    stoppingRef.current = true;
    listeningRef.current = false;
    setListening(false);
    stopAudio();
    const socket = socketRef.current;
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: "finalize" }));
    }
    if (stopTimer.current) clearTimeout(stopTimer.current);
    stopTimer.current = setTimeout(finalize, 2200);
  }, [finalize, stopAudio]);

  const reset = useCallback(() => {
    clearTimers();
    listeningRef.current = false;
    stoppingRef.current = false;
    finalizedRef.current = false;
    finalRef.current = "";
    partialRef.current = "";
    setListening(false);
    setTranscript("");
    setInterim("");
    setLevel(0);
    setError(null);
    stopAudio();
    closeSocket();
  }, [clearTimers, closeSocket, stopAudio]);

  useEffect(
    () => () => {
      clearTimers();
      listeningRef.current = false;
      stopAudio();
      closeSocket();
    },
    [clearTimers, closeSocket, stopAudio],
  );

  return {
    supported,
    listening,
    transcript,
    interim,
    error,
    level,
    start,
    stop,
    reset,
    language,
  };
}
