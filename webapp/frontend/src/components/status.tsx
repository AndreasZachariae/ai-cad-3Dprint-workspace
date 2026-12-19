import { CircleCheck, CircleHelp, CircleX, CircleDashed, Lightbulb, Loader2, CircleAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import type { ProjectSummary } from "@/lib/types";

export type ReqState = "open" | "met" | "violated" | "unverifiable" | "proposed" | "archived";

export function ReqIcon({ state, className }: { state: ReqState; className?: string }) {
  const c = cn("size-3.5 shrink-0", className);
  switch (state) {
    case "met":
      return <CircleCheck className={cn(c, "text-ok")} aria-label="met" />;
    case "violated":
      return <CircleX className={cn(c, "text-bad")} aria-label="violated" />;
    case "unverifiable":
      return <CircleHelp className={cn(c, "text-warn")} aria-label="unverifiable" />;
    case "proposed":
      return <Lightbulb className={cn(c, "text-proposed")} aria-label="proposed" />;
    case "archived":
      return <CircleDashed className={cn(c, "text-muted-foreground/60")} aria-label="archived" />;
    default:
      return <CircleDashed className={cn(c, "text-muted-foreground")} aria-label="open" />;
  }
}

/** Status dot of a project: build/check health first, then busy states. */
export function projectHealth(p: ProjectSummary): { color: string; label: string } {
  if (p.claude_running) return { color: "bg-proposed", label: "Claude is working" };
  if (p.building) return { color: "bg-info", label: "building" };
  if (p.build === "never") return { color: "bg-muted-foreground/40", label: "not built yet" };
  if (p.build === "failed") return { color: "bg-bad", label: "build failed" };
  if (p.build === "errors" || (p.checks && p.checks.errors > 0))
    return { color: "bg-bad", label: "checks failed" };
  if (p.requirements && (p.requirements.violated > 0 || p.requirements.open > 0))
    return { color: "bg-warn", label: "requirements open or violated" };
  if (p.checks && p.checks.warnings > 0) return { color: "bg-warn", label: "warnings" };
  return { color: "bg-ok", label: "all good" };
}

export function Dot({ className, busy }: { className: string; busy?: boolean }) {
  if (busy) return <Loader2 className="size-2.5 shrink-0 animate-spin text-info" />;
  return <span className={cn("inline-block size-2 shrink-0 rounded-full", className)} />;
}

export function CheckCounts({ checks }: { checks: ProjectSummary["checks"] }) {
  if (!checks) return <span className="text-muted-foreground">no build</span>;
  return (
    <span className="inline-flex items-center gap-1.5 tabular-nums">
      <span className="inline-flex items-center gap-0.5 text-ok">
        <CircleCheck className="size-3" />
        {checks.passed}
      </span>
      <span className="inline-flex items-center gap-0.5 text-warn">
        <CircleAlert className="size-3" />
        {checks.warnings}
      </span>
      <span className="inline-flex items-center gap-0.5 text-bad">
        <CircleX className="size-3" />
        {checks.errors}
      </span>
    </span>
  );
}
