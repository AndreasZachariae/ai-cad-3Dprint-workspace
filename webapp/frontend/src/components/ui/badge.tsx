import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

export function Badge({ className, ...props }: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border border-border bg-muted px-1 py-px text-[10px] font-medium leading-none text-muted-foreground uppercase tracking-wide",
        className,
      )}
      {...props}
    />
  );
}
