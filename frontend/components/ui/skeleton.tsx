import { cn } from "@/lib/utils";

function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "animate-pulse rounded-md bg-gradient-to-r from-foreground/[0.04] via-foreground/[0.09] to-foreground/[0.04] animate-shimmer",
        className,
      )}
      {...props}
    />
  );
}

export { Skeleton };
