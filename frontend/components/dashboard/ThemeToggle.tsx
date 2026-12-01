"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";

import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  const isDark = mounted ? resolvedTheme === "dark" : false;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="iconSm"
          className="text-white/75 hover:bg-white/10 hover:text-white"
          onClick={() => setTheme(isDark ? "light" : "dark")}
          aria-label={isDark ? "Passa al tema chiaro" : "Passa al tema scuro"}
        >
          {isDark ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </Button>
      </TooltipTrigger>
      <TooltipContent>
        {isDark ? "Tema chiaro (cucina illuminata)" : "Tema scuro (servizio serale)"}
      </TooltipContent>
    </Tooltip>
  );
}
