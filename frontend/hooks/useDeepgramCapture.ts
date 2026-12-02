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

const TARGET_RATE = 16000;
const MAX_PRE_READY_CHUNKS = 240;

/**
 * Deepgram streaming STT through the FastAPI proxy.
 *
 * Reliability choices:
 * - microphone capture starts immediately and buffers PCM until Deepgram is
 *   ready, so the first words are not lost during the handshake;
 * - audio is batched in ~60 ms chunks to reduce WebSocket overhead;
 * - on stop, the last audio tail is flushed before `finalize` is sent.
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
  const readyRef = useRef(false);
  const finalizeTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stopTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const flushTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const readyTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const levelTimer = useRef(0);

  const pendingChunksRef = useRef<Float32Array[]>([]);
  const pendingLengthRef = useRef(0);
  const pendingThresholdRef = useRef(1024);
  const inputRateRef = useRef(TARGET_RATE);
  const preReadyRef = useRef<ArrayBuffer[]>([]);
  const readyResolveRef = useRef<(() => void) | null>(null);
  const readyRejectRef = useRef<((reason: Error) => void) | null>(null);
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
    for (const timer of [finalizeTimer, stopTimer, flushTimer, readyTimer]) {
      if (timer.current) clearTimeout(timer.current);
      timer.current = null;
    }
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

  const flushPcm = useCallback((force = false) => {
    const chunks = pendingChunksRef.current;
    if (!chunks.length) return;
    if (!force && pendingLengthRef.current < pendingThresholdRef.current) return;

    const merged = new Float32Array(pendingLengthRef.current);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    chunks.length = 0;
    pendingLengthRef.current = 0;

    const inputRate = inputRateRef.current || TARGET_RATE;
    let source = merged;
    if (inputRate !== TARGET_RATE) {
      const ratio = inputRate / TARGET_RATE;
      const length = Math.max(1, Math.floor(merged.length / ratio));
      const resampled = new Float32Array(length);
      for (let index = 0; index < length; index += 1) {
        const position = index * ratio;
        const left = Math.floor(position);
        const right = Math.min(left + 1, merged.length - 1);
        const fraction = position - left;
        resampled[index] = merged[left] * (1 - fraction) + merged[right] * fraction;
      }
      source = resampled;
    }

    const pcm = new Int16Array(source.length);
    for (let index = 0; index < source.length; index += 1) {
      const clamped = Math.max(-1, Math.min(1, source[index]));
      pcm[index] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }

    const socket = socketRef.current;
    if (readyRef.current && socket?.readyState === WebSocket.OPEN) {
      socket.send(pcm.buffer);
    } else if (preReadyRef.current.length < MAX_PRE_READY_CHUNKS) {
      // Buffer the first words while the Deepgram handshake completes.
      preReadyRef.current.push(pcm.buffer);
    }
  }, []);

  const flushPreReady = useCallback(() => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    for (const chunk of preReadyRef.current) {
      socket.send(chunk);
    }
    preReadyRef.current = [];
    flushPcm(true);
  }, [flushPcm]);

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
    flushPcm(true);
    stopAudio();
    closeSocket();
    readyRef.current = false;
    if (text) onFinalRef.current?.(text);
  }, [clearTimers, closeSocket, flushPcm, stopAudio]);

  const scheduleFinalize = useCallback(
    (delay = 450) => {
      if (!stoppingRef.current) return;
      if (finalizeTimer.current) clearTimeout(finalizeTimer.current);
      finalizeTimer.current = setTimeout(finalize, delay);
    },
    [finalize],
  );

  const rejectReady = useCallback((reason: Error) => {
    const reject = readyRejectRef.current;
    readyRejectRef.current = null;
    readyResolveRef.current = null;
    if (readyTimer.current) clearTimeout(readyTimer.current);
    readyTimer.current = null;
    reject?.(reason);
  }, []);

  const handleMessage = useCallback(
    (event: MessageEvent) => {
      let payload: DeepgramEvent;
      try {
        payload = JSON.parse(event.data);
      } catch {
        return;
      }
      if (payload.type === "ready") {
        readyRef.current = true;
        setError(null);
        const resolve = readyResolveRef.current;
        readyResolveRef.current = null;
        readyRejectRef.current = null;
        if (readyTimer.current) clearTimeout(readyTimer.current);
        readyTimer.current = null;
        flushPreReady();
        resolve?.();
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
        if (stoppingRef.current) scheduleFinalize(500);
        return;
      }
      if (payload.type === "utterance_end") {
        if (stoppingRef.current) scheduleFinalize(300);
        return;
      }
      if (payload.type === "error") {
        const message = payload.message || "Errore Deepgram";
        setError(message);
        setListening(false);
        listeningRef.current = false;
        stoppingRef.current = true;
        rejectReady(new Error(message));
        stopAudio();
        scheduleFinalize(50);
      }
    },
    [flushPreReady, rejectReady, scheduleFinalize, stopAudio],
  );

  const sendSamples = useCallback(
    (samples: Float32Array, inputRate: number) => {
      let sum = 0;
      for (let index = 0; index < samples.length; index += 1) {
        sum += samples[index] * samples[index];
      }
      const rms = Math.sqrt(sum / Math.max(1, samples.length));
      const now = performance.now();
      if (now - levelTimer.current > 70) {
        levelTimer.current = now;
        setLevel((previous) => Math.max(Math.min(1, rms * 5), previous * 0.72));
      }

      inputRateRef.current = inputRate;
      pendingChunksRef.current.push(samples);
      pendingLengthRef.current += samples.length;
      flushPcm(false);
    },
    [flushPcm],
  );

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
    readyRef.current = false;
    pendingChunksRef.current = [];
    pendingLengthRef.current = 0;
    preReadyRef.current = [];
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

      const readyPromise = new Promise<void>((resolve, reject) => {
        readyResolveRef.current = () => resolve();
        readyRejectRef.current = reject;
        readyTimer.current = setTimeout(
          () => reject(new Error("Deepgram non ha confermato la connessione")),
          8000,
        );
      });
      socket.onmessage = handleMessage;
      socket.onclose = () => {
        if (!readyRef.current) rejectReady(new Error("Connessione STT chiusa"));
        listeningRef.current = false;
        setListening(false);
        if (!finalizedRef.current) {
          stoppingRef.current = true;
          stopAudio();
          scheduleFinalize(80);
        }
      };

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
      socket.onerror = () => setError("Errore di rete durante la trascrizione.");

      const AudioContextCtor =
        window.AudioContext || (window as any).webkitAudioContext;
      let context: AudioContext;
      try {
        context = new AudioContextCtor({ sampleRate: TARGET_RATE });
      } catch {
        context = new AudioContextCtor();
      }
      contextRef.current = context;
      if (context.state === "suspended") await context.resume();

      inputRateRef.current = context.sampleRate;
      pendingThresholdRef.current = Math.round(
        Math.max(1024, context.sampleRate * 0.06),
      );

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

      // Audio capture is already running and buffering here. Wait for Deepgram
      // before exposing the recording state, then flush the buffered first words.
      await readyPromise;
      listeningRef.current = true;
      setListening(true);
      return true;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Impossibile avviare il microfono.");
      clearTimers();
      listeningRef.current = false;
      setListening(false);
      stopAudio();
      closeSocket();
      readyRef.current = false;
      readyResolveRef.current = null;
      readyRejectRef.current = null;
      return false;
    }
  }, [
    clearTimers,
    closeSocket,
    handleMessage,
    readyRef,
    rejectReady,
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
    flushPcm(true);

    // Keep capturing for a short tail, then stop and finalize. This avoids
    // chopping the last syllable when the operator presses stop.
    if (flushTimer.current) clearTimeout(flushTimer.current);
    flushTimer.current = setTimeout(() => {
      flushPcm(true);
      stopAudio();
      const socket = socketRef.current;
      if (socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "finalize" }));
      }
      if (stopTimer.current) clearTimeout(stopTimer.current);
      stopTimer.current = setTimeout(finalize, 2500);
    }, 200);
  }, [finalize, flushPcm, stopAudio]);

  const reset = useCallback(() => {
    clearTimers();
    listeningRef.current = false;
    stoppingRef.current = false;
    finalizedRef.current = false;
    readyRef.current = false;
    finalRef.current = "";
    partialRef.current = "";
    pendingChunksRef.current = [];
    pendingLengthRef.current = 0;
    preReadyRef.current = [];
    readyResolveRef.current = null;
    readyRejectRef.current = null;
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
