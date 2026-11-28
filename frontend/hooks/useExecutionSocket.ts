"use client";

import { useEffect, useState } from "react";

import { WS_BASE } from "@/lib/api";
import type { RealtimeEvent } from "@/lib/types";
import { useHummyStore } from "@/store/useHummyStore";

export function useExecutionSocket(executionId: string | undefined) {
  const handleRealtime = useHummyStore((state) => state.handleRealtime);
  const setWsConnected = useHummyStore((state) => state.setWsConnected);
  const [status, setStatus] = useState<"connecting" | "open" | "closed">("connecting");

  useEffect(() => {
    if (!executionId) return;
    let closed = false;
    let attempt = 0;
    let socket: WebSocket | null = null;
    let ping: ReturnType<typeof setInterval> | null = null;
    let reconnect: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      setStatus("connecting");
      socket = new WebSocket(`${WS_BASE}/ws/executions/${executionId}`);

      socket.onopen = () => {
        attempt = 0;
        setStatus("open");
        setWsConnected(true);
        ping = setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) socket.send("ping");
        }, 20000);
      };

      socket.onmessage = (message) => {
        try {
          const event = JSON.parse(message.data) as RealtimeEvent;
          handleRealtime(event);
        } catch {
          // Ignore malformed frames.
        }
      };

      socket.onerror = () => socket?.close();

      socket.onclose = () => {
        setStatus("closed");
        setWsConnected(false);
        if (ping) clearInterval(ping);
        if (!closed) {
          attempt += 1;
          const delay = Math.min(8000, 700 * 2 ** Math.min(attempt, 4));
          reconnect = setTimeout(connect, delay);
        }
      };
    };

    connect();

    return () => {
      closed = true;
      if (ping) clearInterval(ping);
      if (reconnect) clearTimeout(reconnect);
      socket?.close();
      setWsConnected(false);
    };
  }, [executionId, handleRealtime, setWsConnected]);

  return status;
}
