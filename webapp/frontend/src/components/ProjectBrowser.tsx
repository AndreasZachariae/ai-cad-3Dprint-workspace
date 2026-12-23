// Left pane (spec §13.3 "Project browser"): projects → parts, status dot, filter, + New.
import { Box, ChevronDown, ChevronRight, Plus, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useConnected } from "@/lib/events";
import { cn } from "@/lib/utils";
import { useStore } from "@/store";
import { NewProjectDialog } from "./NewProjectDialog";
import { Dot, projectHealth } from "./status";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Tip } from "./ui/tooltip";

export function ProjectBrowser() {
  const { projects, slug, select } = useStore();
  const connected = useConnected();
  const [filter, setFilter] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [creating, setCreating] = useState(false);

  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return projects.filter(
      (p) =>
        (showArchived || p.status !== "archived") &&
        (!f ||
          p.slug.includes(f) ||
          p.name.toLowerCase().includes(f) ||
          p.parts.some((x) => x.toLowerCase().includes(f))),
    );
  }, [projects, filter, showArchived]);
  const archived = projects.filter((p) => p.status === "archived").length;

  return (
    <div className="flex h-full flex-col bg-panel">
      <div className="flex h-9 items-center justify-between border-b border-border px-2">
        <span className="text-[11px] font-semibold tracking-wider text-muted-foreground uppercase">
          Projects
        </span>
        <Tip content={connected ? "Live sync connected" : "Backend not reachable; retrying"}>
          <span
            className={cn("size-2 rounded-full", connected ? "bg-ok" : "bg-bad animate-pulse")}
            aria-label={connected ? "connected" : "disconnected"}
          />
        </Tip>
      </div>
      <div className="flex flex-col gap-1.5 border-b border-border p-2">
        <div className="relative">
          <Search className="pointer-events-none absolute top-1.5 left-1.5 size-3.5 text-muted-foreground" />
          <Input
            className="w-full pl-6"
            placeholder="Filter"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Filter projects"
          />
        </div>
        <Button variant="outline" className="w-full" onClick={() => setCreating(true)}>
          <Plus /> New project
        </Button>
      </div>
      <nav className="flex-1 overflow-auto py-1" aria-label="Projects">
        {shown.map((p) => {
          const health = projectHealth(p);
          const expanded = open[p.slug] ?? p.slug === slug;
          const active = p.slug === slug;
          return (
            <div key={p.slug}>
              <div
                className={cn(
                  "group flex h-7 cursor-pointer items-center gap-1 pr-2 pl-1",
                  active ? "bg-accent text-foreground" : "hover:bg-muted",
                )}
                onClick={() => select(p.slug)}
              >
                <button
                  type="button"
                  className="rounded p-0.5 text-muted-foreground hover:bg-background/60"
                  aria-label={expanded ? "Collapse" : "Expand"}
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpen((o) => ({ ...o, [p.slug]: !expanded }));
                  }}
                >
                  {expanded ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
                </button>
                <Tip content={`${health.label}${p.pending_requests ? ` · ${p.pending_requests} pending request(s)` : ""}`}>
                  <span className="flex items-center">
                    <Dot className={health.color} busy={p.building || p.claude_running} />
                  </span>
                </Tip>
                <span className={cn("ml-1 flex-1 truncate", p.status === "archived" && "text-muted-foreground line-through")}>
                  {p.slug}
                </span>
                {(p.open_questions ?? 0) > 0 && (
                  <Tip content={`Claude asks ${p.open_questions} question(s): open the project to answer`}>
                    <span className="rounded bg-proposed/20 px-1 text-[10px] text-proposed tabular-nums">
                      ?{p.open_questions}
                    </span>
                  </Tip>
                )}
                {p.pending_requests > 0 && (
                  <span className="rounded bg-warn/20 px-1 text-[10px] text-warn tabular-nums">
                    {p.pending_requests}
                  </span>
                )}
              </div>
              {expanded &&
                p.parts.map((part) => (
                  <div
                    key={part}
                    className="flex h-6 cursor-pointer items-center gap-1.5 pl-9 text-muted-foreground hover:bg-muted"
                    onClick={() => select(p.slug)}
                  >
                    <Box className="size-3" />
                    <span className="truncate">{part}</span>
                  </div>
                ))}
              {expanded && p.parts.length === 0 && (
                <div className="h-6 pl-9 text-[11px] text-muted-foreground italic">no parts yet</div>
              )}
            </div>
          );
        })}
        {shown.length === 0 && (
          <p className="px-3 py-4 text-xs text-muted-foreground">
            {projects.length ? "No project matches." : "No projects yet. Create one with “New project”."}
          </p>
        )}
      </nav>
      {archived > 0 && (
        <label className="flex items-center gap-1.5 border-t border-border px-2 py-1.5 text-[11px] text-muted-foreground">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          Show archived ({archived})
        </label>
      )}
      <NewProjectDialog open={creating} onOpenChange={setCreating} />
    </div>
  );
}
