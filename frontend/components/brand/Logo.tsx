import { ChefHat } from "lucide-react";

import { cn } from "@/lib/utils";

export function Logo({ compact = false, className }: { compact?: boolean; className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <div className="relative grid size-9 shrink-0 place-items-center rounded-[11px] bg-gradient-to-br from-primary to-[#d4932f] text-primary-foreground shadow-[0_10px_30px_-12px_rgba(242,184,75,0.8)]">
        <ChefHat className="size-5" strokeWidth={2.1} />
        <span className="absolute -top-1 left-1/2 flex -translate-x-1/2 gap-[3px]">
          <span className="size-[3px] rounded-full bg-primary/60 animate-float" />
          <span
            className="size-[3px] rounded-full bg-primary/80 animate-float"
            style={{ animationDelay: "-1.4s" }}
          />
          <span
            className="size-[3px] rounded-full bg-primary/40 animate-float"
            style={{ animationDelay: "-2.8s" }}
          />
        </span>
      </div>
      {!compact && (
        <div className="leading-none">
          <div className="font-display text-[22px] font-semibold tracking-[-0.02em] text-foreground">
            Hummy
          </div>
          <div className="mt-1 text-[9px] font-medium uppercase tracking-[0.26em] text-muted-foreground">
            Sous-chef AI
          </div>
        </div>
      )}
    </div>
  );
}
