import { cn } from "@/lib/utils";

export function Logo({
  compact = false,
  tone = "default",
  className,
}: {
  compact?: boolean;
  tone?: "default" | "onBrand";
  className?: string;
}) {
  const onBrand = tone === "onBrand";
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <span className="relative inline-flex h-12 items-center px-1">
        {/* Cornice del logo, aperta ai lati dove passa la scritta */}
        <svg
          viewBox="0 0 40 52"
          aria-hidden="true"
          className="absolute left-1/2 top-1/2 h-12 -translate-x-1/2 -translate-y-1/2"
        >
          <path
            d="M3 18V2.5h34V18M3 34v15.5h34V34"
            fill="none"
            stroke="var(--signal)"
            strokeWidth="3"
          />
        </svg>
        <span
          className={cn(
            "relative text-[22px] font-bold leading-none tracking-[-0.01em]",
            onBrand ? "text-brand-foreground" : "text-brand dark:text-foreground",
          )}
        >
          Humamy
        </span>
      </span>
      {!compact && (
        <span
          className={cn(
            "hidden border-l pl-2.5 text-[13px] font-medium leading-tight sm:block",
            onBrand
              ? "border-white/30 text-brand-foreground/85"
              : "border-line text-muted-foreground",
          )}
        >
          Sous-chef
        </span>
      )}
    </div>
  );
}
