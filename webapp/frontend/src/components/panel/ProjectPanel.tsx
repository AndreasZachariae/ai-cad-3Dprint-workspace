// Middle pane (spec §13.2): the selected project's inputs, requirements, print settings,
// parameters and status; Claude's questions on top (D-061).
import { Hammer, Lock, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { ProjectStatus } from "@/lib/types";
import { useStore } from "@/store";
import { Dot, projectHealth } from "../status";
import { Button } from "../ui/button";
import { Select } from "../ui/input";
import { InputsSection } from "./InputsSection";
import { MeasurementsSection } from "./MeasurementsSection";
import { ParamsSection } from "./ParamsSection";
import { PrintSection } from "./PrintSection";
import { QuestionsBanner } from "./QuestionsBanner";
import { RequirementsSection } from "./RequirementsSection";
import { StatusSection } from "./StatusSection";

export function ProjectPanel() {
  const { slug, detail, detailError, config, act, reloadDetail, projects, run, builds } = useStore();
  if (!slug)
    return (
      <div className="flex h-full items-center justify-center p-6 text-center text-xs text-muted-foreground">
        Select a project on the left, or create a new one.
      </div>
    );
  if (detailError) return <div className="p-4 text-xs text-bad">{detailError}</div>;
  if (!detail) return <div className="p-4 text-xs text-muted-foreground">Loading {slug}…</div>;
  const summary = projects.find((p) => p.slug === slug) ?? detail.summary;
  const health = projectHealth(summary);
  const pf = detail.project;
  const locked = run?.slug === slug && (run.status === "running" || run.status === "cancelling");

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-9 shrink-0 items-center gap-2 border-b border-border px-3">
        <Dot className={health.color} busy={summary.building || summary.claude_running} />
        <h1 className="flex-1 truncate text-sm font-semibold" title={pf?.purpose}>
          {pf?.name ?? slug} <span className="font-normal text-muted-foreground">{slug}</span>
        </h1>
        {pf && (
          <Select
            className="h-6"
            value={pf.status}
            onChange={async (e) => {
              if (await act(() => api.patchProject(slug, { status: e.target.value as ProjectStatus }))) reloadDetail();
            }}
            aria-label="Project status"
            disabled={locked}
          >
            {(config?.project_statuses ?? [pf.status]).map((s) => <option key={s}>{s}</option>)}
          </Select>
        )}
      </header>
      {locked && (
        <div className="flex items-center gap-1.5 border-b border-border bg-proposed/10 px-3 py-1 text-[11px] text-proposed">
          <Lock className="size-3" /> Claude is working on this project; edits are paused until the run ends.
        </div>
      )}
      {detail.stale.length > 0 && !locked && !(builds[slug]?.running || detail.build) && (
        <div className="flex items-center gap-1.5 border-b border-border bg-warn/10 px-3 py-1 text-[11px]">
          <RefreshCw className="size-3 text-warn" />
          <span className="flex-1">{detail.stale.join(", ")} changed after the last build: model, checks and report may be out of date.</span>
          <Button size="sm" variant="outline" onClick={() => act(() => api.build(slug))}>
            <Hammer /> Rebuild
          </Button>
        </div>
      )}
      {detail.error && <div className="border-b border-border bg-bad/10 px-3 py-1 text-[11px] text-bad">{detail.error}</div>}
      <QuestionsBanner />
      <div className="flex-1 overflow-auto">
        {pf?.purpose && <p className="border-b border-border px-3 py-2 text-xs text-muted-foreground">{pf.purpose}</p>}
        <fieldset disabled={locked} className="contents">
          <InputsSection />
          <MeasurementsSection />
          <RequirementsSection />
          <PrintSection />
          <ParamsSection />
        </fieldset>
        <StatusSection />
      </div>
    </div>
  );
}
