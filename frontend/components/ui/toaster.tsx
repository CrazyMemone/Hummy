"use client";

import { useTheme } from "next-themes";
import { Toaster as SonnerToaster } from "sonner";

export function Toaster() {
  const { resolvedTheme } = useTheme();
  return (
    <SonnerToaster
      theme={resolvedTheme === "light" ? "light" : "dark"}
      position="top-right"
      toastOptions={{
        style: {
          background: resolvedTheme === "light" ? "#fffdf8" : "#15151a",
          border: resolvedTheme === "light" ? "1px solid #ddd3c3" : "1px solid #2a2a31",
          color: resolvedTheme === "light" ? "#1c1812" : "#f5f0e6",
        },
      }}
    />
  );
}
