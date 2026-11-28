"use client";

import { useEffect, useState } from "react";

import { useHummyStore } from "@/store/useHummyStore";

/** Server-aligned clock so timer seconds are identical across clients. */
export function useServerNow(intervalMs = 1000): number {
  const clockOffset = useHummyStore((state) => state.clockOffset);
  const [now, setNow] = useState(() => Date.now() + clockOffset);

  useEffect(() => {
    const tick = () => setNow(Date.now() + clockOffset);
    tick();
    const id = setInterval(tick, intervalMs);
    return () => clearInterval(id);
  }, [clockOffset, intervalMs]);

  return now;
}
