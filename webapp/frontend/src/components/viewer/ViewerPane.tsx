// Right pane (spec §13.2): view toggles, the 3D viewer with a permanent bbox overlay, the
// drawing and renders tabs, and the run log drawer.
import { Box, Crosshair, Image, Layers, Loader2, Ruler, Scissors, SquareDashed, Tag, Triangle, FileImage, Info, Monitor, Moon, Sun } from "lucide-react";
import { useCallback, useState } from "react";
import { fmtSize } from "@/lib/utils";
import { dimTarget, isShown, useDims } from "@/dims";
import { useStore } from "@/store";
import { useTheme, type ThemeChoice } from "@/theme";
import { useViewerPrefs } from "@/viewerPrefs";
import { Button } from "../ui/button";
import { Tip } from "../ui/tooltip";
import { CadViewer, type ViewerHandle } from "./CadViewer";
import { DimOverlay } from "./DimOverlay";
import { DrawingView, Empty } from "./DrawingView";
import { RendersView } from "./RendersView";
import { RunLog } from "./RunLog";

export function ViewerPane() {
  const { slug, detail, sceneVersion, builds } = useStore();
  const prefs = useViewerPrefs();
  const [handle, setHandle] = useState<ViewerHandle | null>(null);
  const [tool, setTool] = useState<string | null>(null);
  const [tab, setTab] = useState("tree");
  const [status, setStatus] = useState<{ s: string; m?: string }>({ s: "loading" });
  const onHandle = useCallback((h: ViewerHandle | null) => setHandle(h), []);
  const onStatus = useCallback((s: string, m?: string) => setStatus({ s, m }), []);
  const hasRefs = (detail?.inputs.refs.length ?? 0) > 0;
  const build = slug ? builds[slug] : undefined;
  const dims = useDims();
  const mine = dims.slug === slug ? dims.dims : [];
  const shownCount = mine.filter((d) => isShown(dims, dimTarget(d))).length;

  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-9 shrink-0 flex-wrap items-center gap-1 border-b border-border px-2 py-1">
        <div className="flex rounded-md border border-input p-px">
          {(["3d", "drawing", "renders"] as const).map((t) => (
            <Button key={t} size="sm" variant={prefs.tab === t ? "default" : "ghost"} className="h-5" onClick={() => prefs.set({ tab: t })}>
              {t === "3d" ? <Box /> : t === "drawing" ? <FileImage /> : <Image />}
              {t === "3d" ? "3D" : t === "drawing" ? "Drawing" : "Renders"}
            </Button>
          ))}
        </div>
        {prefs.tab === "3d" && (
          <>
            <span className="mx-1 h-4 w-px bg-border" />
            <div className="flex rounded-md border border-input p-px">
              {(["design", "print"] as const).map((m) => (
                <Button key={m} size="sm" variant={prefs.mode === m ? "default" : "ghost"} className="h-5" onClick={() => prefs.set({ mode: m })}>
                  {m === "design" ? "Design view" : "Print view"}
                </Button>
              ))}
            </div>
            <Tip content="Print bed and build volume of the selected printer (print view)">
              <Button size="sm" variant="toggle" on={prefs.bed} disabled={prefs.mode !== "print"} onClick={() => prefs.set({ bed: !prefs.bed })}><SquareDashed /> Bed</Button>
            </Tip>
            <Tip content="Faces steeper than the overhang limit, in red (print view)">
              <Button size="sm" variant="toggle" on={prefs.overhangs} disabled={prefs.mode !== "print"} onClick={() => prefs.set({ overhangs: !prefs.overhangs })}><Triangle /> Overhangs</Button>
            </Tip>
            <Tip content={hasRefs ? "Ghosted reference geometry (design view)" : "No reference files in input/refs"}>
              <Button size="sm" variant="toggle" on={prefs.refs && hasRefs} disabled={!hasRefs || prefs.mode !== "design"} onClick={() => prefs.set({ refs: !prefs.refs })}><Layers /> Refs</Button>
            </Tip>
            <Tip content={mine.length ? `Dimension lines from critical_dims() (design view): ${shownCount} of ${mine.length} ticked in the Parameters panel. Parameters and measured dimensions that check a requirement are on by default; tick others there to watch side effects. Off: only the line under the mouse.` : "No dimension lines: model.py has no critical_dims() (rebuild after adding them)"}>
              <Button size="sm" variant="toggle" on={prefs.dims} disabled={prefs.mode !== "design" || !mine.length} onClick={() => prefs.set({ dims: !prefs.dims })}><Tag /> Dims{mine.length ? ` ${shownCount}/${mine.length}` : ""}</Button>
            </Tip>
            <Tip content="Clipping planes (opens the viewer's Clip tab)">
              <Button size="sm" variant="toggle" on={tab === "clip"} onClick={() => handle?.setClip(tab !== "clip")}><Scissors /> Clip</Button>
            </Tip>
            <Tip content="Measure distance and angle: click two faces, edges or vertices">
              <Button size="sm" variant="toggle" on={tool === "distance"} onClick={() => handle?.setTool("distance", tool !== "distance")}><Ruler /> Measure</Button>
            </Tip>
            <Tip content="Properties of one face, edge or vertex (area, length, radius, angle to XY)">
              <Button size="sm" variant="toggle" on={tool === "properties"} onClick={() => handle?.setTool("properties", tool !== "properties")}><Info /> Properties</Button>
            </Tip>
            <Tip content="Reset to the iso view">
              <Button size="icon" variant="ghost" onClick={() => handle?.setView("iso")} aria-label="Iso view"><Crosshair /></Button>
            </Tip>
          </>
        )}
        <ThemeSwitch />
        <span className="flex-1" />
        {build?.running && (
          <span className="flex items-center gap-1 text-[11px] text-info"><Loader2 className="size-3 animate-spin" /> building: {build.stages.at(-1) ?? "start"}</span>
        )}
      </div>
      <div className="relative min-h-0 flex-1">
        {!slug ? (
          <Empty text="No project selected." />
        ) : (
          <>
            <div className={prefs.tab === "3d" ? "absolute inset-0" : "invisible absolute inset-0"}>
              <CadViewer
                slug={slug}
                sceneVersion={sceneVersion}
                mode={prefs.mode}
                bed={prefs.bed}
                overhangs={prefs.overhangs}
                refs={prefs.refs}
                hiddenRefs={prefs.hiddenRefs}
                onHandle={onHandle}
                onToolChange={setTool}
                onTabChange={setTab}
                onStatus={onStatus}
              />
              {status.s !== "ready" && (
                <div className={`pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-muted-foreground ${status.s === "loading" ? "bg-background/70" : "bg-background"}`}>
                  {status.s === "loading" ? "Loading model…" : status.s === "empty" ? "No model yet: build the project (Rebuild) or let Claude generate it." : `Viewer error: ${status.m}`}
                </div>
              )}
              <DimOverlay handle={handle} slug={slug} active={status.s === "ready" && prefs.tab === "3d" && prefs.mode === "design"} master={prefs.dims} />
              {status.s === "ready" && <BBoxOverlay />}
            </div>
            {prefs.tab === "drawing" && <DrawingView />}
            {prefs.tab === "renders" && <RendersView />}
          </>
        )}
      </div>
      <RunLog />
    </div>
  );
}

const NEXT_THEME: Record<ThemeChoice, ThemeChoice> = { system: "light", light: "dark", dark: "system" };

/** Colour theme: one click cycles system → light → dark. */
function ThemeSwitch() {
  const { choice, theme, set } = useTheme();
  const Icon = choice === "system" ? Monitor : choice === "dark" ? Moon : Sun;
  const now = choice === "system" ? `follows the system (now ${theme})` : choice;
  return (
    <Tip content={`Theme: ${now}. Click for ${NEXT_THEME[choice]}.`}>
      <Button size="icon" variant="ghost" onClick={() => set(NEXT_THEME[choice])} aria-label={`Theme: ${now}`} data-testid="theme-switch"><Icon /></Button>
    </Tip>
  );
}

/** Permanent bbox overlay (spec §13.3): per part and assembly, design or print orientation. */
function BBoxOverlay() {
  const { detail, config } = useStore();
  const { mode } = useViewerPrefs();
  const report = detail?.report;
  if (!report) return null;
  const rows: { label: string; size: number[] | undefined; extra?: string }[] = [];
  if (mode === "design") {
    if (report.parts.length > 1 && report.assembly) rows.push({ label: "assembly", size: report.assembly.bbox.size });
    for (const p of report.parts) rows.push({ label: p.name, size: p.bbox.size });
  } else {
    for (const p of report.parts) {
      const chosen = p.orientation?.candidates.find((c) => c.name === p.orientation?.chosen);
      const fit = report.checks.find((c) => c.id === `fits_printer:${p.name}`);
      const printer = config?.printers.find((x) => x.id === (fit?.details.id as string))?.name ?? (fit?.details.id as string | undefined);
      rows.push({ label: p.name, size: chosen?.size_mm ?? p.bbox.size, extra: [p.orientation?.chosen, printer].filter(Boolean).join(" · ") });
    }
  }
  return (
    <div className="pointer-events-none absolute right-2 bottom-2 rounded-md border border-border bg-background/85 px-2 py-1 font-mono text-[11px] shadow-sm backdrop-blur" data-testid="bbox-overlay">
      {rows.map((r) => (
        <div key={r.label} className="flex gap-2 whitespace-nowrap">
          <span className="text-muted-foreground">bbox {r.label}:</span>
          <span className="tabular-nums">{fmtSize(r.size)}</span>
          {r.extra && <span className="text-muted-foreground">({r.extra})</span>}
        </div>
      ))}
    </div>
  );
}
