// Parameters (spec §13.3): sliders/number inputs from params.json → Rebuild runs `cad build`
// with the overrides saved in project.yaml (no Claude, D-037), progress via SSE.
// Dimension lines in the 3D viewer (D-052, D-057): the tick box at the end of a row shows
// that parameter's line (on by default); "Measured dimensions" lists the lines no parameter
// sets directly (on by default when they check a requirement) and marks the ones the last
// rebuild changed, so the side effects of a change are visible. Hovering a row highlights
// its line. Parameters without a line (construction details, sizes of the surroundings) are
// folded into "More parameters" when there are many of them.
import { ChevronDown, ChevronRight, Hammer, Info, Loader2, Lock, RotateCcw, Tag } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type DimTarget, dimKey, dimTarget, dimTitle, isIndirect, isShown, paramTarget, setHover, setShown, useDims } from "@/dims";
import { api } from "@/lib/api";
import type { ParamSpec, Requirement, SceneDim } from "@/lib/types";
import { cn, fmtNum } from "@/lib/utils";
import { useStore } from "@/store";
import { Button } from "../ui/button";
import { Input, Select } from "../ui/input";
import { Section } from "../ui/section";
import { Slider } from "../ui/slider";
import { Tip } from "../ui/tooltip";

type Value = number | string | boolean;
/** Fold the parameters without a dimension line away from this many on. */
const FOLD_MIN = 4;
const STAGES = ["load", "build", "analysis", "analyze", "export", "drawings", "scene", "render", "checks"];

export function ParamsSection() {
  const { detail, act, builds, reloadDetail, run } = useStore();
  const dims = useDims();
  const mine = dims.slug === detail?.slug ? dims.dims : [];
  const schema = detail?.params?.schema ?? [];
  const [values, setValues] = useState<Record<string, Value>>({});
  const key = JSON.stringify(schema.map((s) => [s.name, s.value]));
  useEffect(() => {
    setValues(Object.fromEntries(schema.map((s) => [s.name, s.value])));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (!detail) return null;
  const build = builds[detail.slug];
  const running = Boolean(build?.running || detail.build);
  const claudeBusy = run?.slug === detail.slug && (run.status === "running" || run.status === "cancelling");
  const changed = schema.filter((s) => values[s.name] !== undefined && values[s.name] !== s.value);
  const overrides = detail.project?.params ?? {};
  const measured = mine.filter((d) => !d.param);
  // The parameters with a dimension line first; the others fold away when there are many.
  const withLine = new Set(mine.map((d) => d.param).filter(Boolean));
  const others = schema.filter((s) => !withLine.has(s.name));
  const fold = withLine.size > 0 && others.length >= FOLD_MIN;
  const main = fold ? schema.filter((s) => withLine.has(s.name)) : schema;

  const rebuild = async () => {
    if (changed.length) {
      const params: Record<string, Value | null> = {};
      for (const s of changed) params[s.name] = values[s.name] === s.default ? null : values[s.name];
      const ok = await act(() => api.patchProject(detail.slug, { params }));
      if (!ok) return;
    }
    await act(() => api.build(detail.slug));
  };
  const resetAll = async () => {
    const params = Object.fromEntries(Object.keys(overrides).map((k) => [k, null]));
    if (await act(() => api.patchProject(detail.slug, { params }), "Overrides removed")) {
      await reloadDetail();
    }
  };

  const row = (s: ParamSpec) => {
    const lines = mine.filter((d) => d.param === s.name);
    const target = paramTarget(s.name);
    return (
      <Hoverable key={s.name} target={target} active={lines.length > 0} param={s.name}>
        <ParamRow
          spec={s}
          value={values[s.name] ?? s.value}
          overridden={s.name in overrides}
          lines={lines}
          toggle={<LineToggle target={target} lines={lines} shown={isShown(dims, target)} label={s.name} />}
          onChange={(v) => setValues({ ...values, [s.name]: v })}
        />
      </Hoverable>
    );
  };
  const progress = build?.running ? Math.round((100 * build.stages.length) / STAGES.length) : 0;
  return (
    <Section
      title={`Parameters${schema.length ? ` (${schema.length})` : ""}`}
      right={
        Object.keys(overrides).length > 0 && (
          <Tip content="Remove all overrides (back to the model.py defaults)">
            <button type="button" className="rounded p-0.5 text-muted-foreground hover:bg-muted" onClick={resetAll} aria-label="Reset overrides">
              <RotateCcw className="size-3" />
            </button>
          </Tip>
        )
      }
    >
      {schema.length === 0 && <p className="text-xs text-muted-foreground">No parameters yet: build the project first.</p>}
      <div className="flex flex-col gap-1" onMouseLeave={() => setHover(null)}>
        {main.map(row)}
      </div>
      {fold && (
        <MoreParams
          count={others.length}
          touched={others.filter((s) => s.name in overrides || (values[s.name] !== undefined && values[s.name] !== s.value)).length}
        >
          {others.map(row)}
        </MoreParams>
      )}
      <div className="mt-2 flex items-center gap-2">
        <Button onClick={rebuild} disabled={running || claudeBusy}>
          {running ? <Loader2 className="animate-spin" /> : <Hammer />}
          {running ? "Building…" : changed.length ? `Rebuild with ${changed.length} change${changed.length > 1 ? "s" : ""}` : "Rebuild"}
        </Button>
        {changed.length > 0 && !running && (
          <Button variant="ghost" size="sm" onClick={() => setValues(Object.fromEntries(schema.map((s) => [s.name, s.value])))}>Undo</Button>
        )}
        {running && (
          <div className="flex flex-1 flex-col gap-0.5">
            <div className="h-1 overflow-hidden rounded bg-muted">
              <div className="h-full bg-primary transition-all" style={{ width: `${progress}%` }} />
            </div>
            <span className="text-[10px] text-muted-foreground">{build?.stages.at(-1) ?? "starting"}</span>
          </div>
        )}
        {!running && build?.status && (
          <span className={cn("text-[11px]", build.status === "ok" ? "text-ok" : "text-bad")}>
            last rebuild: {build.status}
          </span>
        )}
      </div>
      {measured.length > 0 && <MeasuredDims dims={measured} requirements={detail.project?.requirements ?? []} />}
    </Section>
  );
}

/** The parameters without a dimension line, folded: open by itself when one of them is
 * overridden or edited, so a change is never hidden. */
function MoreParams({ count, touched, children }: { count: number; touched: number; children: ReactNode }) {
  const [open, setOpen] = useState<boolean | null>(null); // null: automatic
  const expanded = open ?? touched > 0;
  return (
    <div className="mt-1.5" data-testid="more-params">
      <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
        <button type="button" className="flex flex-1 items-center gap-1 hover:text-foreground" onClick={() => setOpen(!expanded)} aria-expanded={expanded}>
          {expanded ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          More parameters ({count})
          {touched > 0 && <span className="rounded bg-primary/10 px-1 text-primary">{touched} changed</span>}
        </button>
        <Tip content={"Parameters without a dimension line in the 3D viewer: construction details (walls, fillets, gaps) and sizes of the surroundings (the parts it holds, screws).\nThey can be changed like the ones above; they are folded away to keep the list short."}>
          <Info className="size-3 cursor-default" aria-label="About more parameters" />
        </Tip>
      </div>
      {expanded && <div className="mt-1 flex flex-col gap-1">{children}</div>}
    </div>
  );
}

/** Row wrapper: hover ↔ dimension line in the viewer, and "jump here" from a label click. */
function Hoverable({ target, active, param, children }: { target: DimTarget; active: boolean; param?: string; children: ReactNode }) {
  const { hover, focus } = useDims();
  const ref = useRef<HTMLDivElement>(null);
  const [flash, setFlash] = useState(false);
  useEffect(() => {
    if (focus?.target !== target || Date.now() - focus.at > 1500) return;
    ref.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    ref.current?.querySelector<HTMLElement>("[role=slider],select,input:not([type=checkbox])")?.focus();
    setFlash(true);
    const t = setTimeout(() => setFlash(false), 1200);
    return () => clearTimeout(t);
  }, [focus, target]);
  return (
    <div
      ref={ref}
      className={cn("-mx-1 rounded px-1 transition-colors", hover === target && active && "bg-orange-500/10", flash && "bg-orange-500/25")}
      onMouseEnter={() => setHover(active ? target : null)}
      data-param={param}
      data-target={target}
    >
      {children}
    </div>
  );
}

/** The tick box that shows a parameter's (or a measured) dimension line in the viewer. */
function LineToggle({ target, lines, shown, label }: { target: DimTarget; lines: SceneDim[]; shown: boolean; label: string }) {
  if (!lines.length) {
    return (
      <Tip content="No dimension line: critical_dims() in model.py draws none for this parameter">
        <span className="w-3.5 shrink-0 text-center text-[10px] text-muted-foreground/50">–</span>
      </Tip>
    );
  }
  const tip = [
    shown ? "Its dimension line is shown in the 3D viewer (untick to hide it)." : "Tick to show its dimension line in the 3D viewer.",
    ...lines.map((d) => `• ${dimTitle(d) ?? d.param ?? "line"}: ${d.text}${d.requirement ? ` (${d.requirement})` : ""}`),
  ].join("\n");
  return (
    <Tip content={tip}>
      <input
        type="checkbox"
        className="size-3.5 shrink-0 cursor-pointer accent-primary"
        checked={shown}
        onChange={(e) => setShown([target], e.target.checked)}
        aria-label={`Show the dimension line of ${label}`}
      />
    </Tip>
  );
}

function ParamRow({ spec, value, overridden, lines, toggle, onChange }: { spec: ParamSpec; value: Value; overridden: boolean; lines: SceneDim[]; toggle: ReactNode; onChange: (v: Value) => void }) {
  const indirect = lines.filter(isIndirect);
  const tip = [
    spec.doc || spec.name,
    `default ${String(spec.default)}${spec.unit ? ` ${spec.unit}` : ""}${spec.min !== null ? ` · ${spec.min}…${spec.max}` : ""}`,
    lines.length ? "Has a dimension line in the 3D viewer: hover to highlight it." : "",
    ...indirect.map((d) => `Sets its line only indirectly: the line measures ${fmtNum(d.value, 2)}, the parameter is ${fmtNum(d.param_value, 2)} (clearances or other parameters are added).`),
  ]
    .filter(Boolean)
    .join("\n");
  const label = (
    <Tip content={tip}>
      <span className={cn("flex w-[42%] shrink-0 cursor-default items-center gap-1 font-mono text-[11px]", overridden && "text-primary")}>
        <span className="truncate">{spec.name}</span>
        {lines.length > 0 && <Tag className="size-2.5 shrink-0 text-primary/60" aria-label="has a dimension line" />}
        {indirect.length > 0 && <Info className="size-2.5 shrink-0 text-warn" aria-label="sets its line indirectly" />}
      </span>
    </Tip>
  );
  if (spec.type === "bool")
    return (
      <div className="flex items-center gap-2">
        {label}
        <input type="checkbox" className="flex-1" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} aria-label={spec.name} />
        {toggle}
      </div>
    );
  if (spec.choices)
    return (
      <div className="flex items-center gap-2">
        {label}
        <Select className="flex-1" value={String(value)} onChange={(e) => onChange(spec.type === "str" ? e.target.value : Number(e.target.value))}>
          {spec.choices.map((c) => <option key={String(c)} value={String(c)}>{String(c)}</option>)}
        </Select>
        {toggle}
      </div>
    );
  if (spec.type === "str")
    return (
      <div className="flex items-center gap-2">
        {label}
        <Input className="flex-1" value={String(value)} onChange={(e) => onChange(e.target.value)} />
        {toggle}
      </div>
    );
  const num = Number(value);
  const step = spec.step ?? (spec.type === "int" ? 1 : 0.1);
  const min = spec.min ?? Math.min(0, num);
  const max = spec.max ?? Math.max(num * 2, 1);
  const decimals = Math.max(0, (String(step).split(".")[1] ?? "").length);
  return (
    <div className="flex items-center gap-2">
      {label}
      <Slider label={spec.name} value={num} min={min} max={max} step={step} onChange={(v) => onChange(Number(v.toFixed(decimals)))} />
      <input
        className="h-6 w-14 shrink-0 rounded border border-input bg-background px-1 text-right text-[11px] tabular-nums outline-none focus:border-primary"
        type="number"
        value={num}
        step={step}
        min={spec.min ?? undefined}
        max={spec.max ?? undefined}
        onChange={(e) => e.target.value !== "" && onChange(spec.type === "int" ? Math.round(Number(e.target.value)) : Number(e.target.value))}
        aria-label={`${spec.name} value`}
      />
      <span className="w-5 shrink-0 text-[10px] text-muted-foreground">{spec.unit}</span>
      {toggle}
    </div>
  );
}

/** Dimension lines that no parameter sets: results of the geometry, often requirement
 * checks. Ticked ones are drawn in the viewer; the last rebuild's changes are marked. */
function MeasuredDims({ dims, requirements }: { dims: SceneDim[]; requirements: Requirement[] }) {
  const st = useDims();
  const changedCount = dims.filter((d) => st.changed[dimKey(d)] !== undefined).length;
  const shownCount = dims.filter((d) => isShown(st, dimTarget(d))).length;
  // null: automatic (open when the last rebuild changed one); a click decides from then on.
  const [open, setOpen] = useState<boolean | null>(null);
  const expanded = open ?? changedCount > 0;
  const focus = st.focus;
  useEffect(() => {
    if (focus?.target.startsWith("d:")) setOpen(true); // a measured label was clicked
  }, [focus]);
  const parts = new Set(dims.map((d) => d.part));
  const reqText = (id: string | null) => (id ? requirements.find((r) => r.id === id)?.text : undefined);
  const targets = dims.map(dimTarget);
  return (
    <div className="mt-2 border-t border-border pt-1.5" data-testid="measured-dims">
      <div className="flex items-center gap-1 text-[11px] text-muted-foreground">
        <button type="button" className="flex flex-1 items-center gap-1 hover:text-foreground" onClick={() => setOpen(!expanded)} aria-expanded={expanded}>
          {expanded ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          Measured dimensions ({dims.length}{shownCount ? `, ${shownCount} shown` : ""})
          {changedCount > 0 && <span className="rounded bg-warn/15 px-1 text-warn">{changedCount} changed by the last rebuild</span>}
        </button>
        <Tip content={"Lengths that follow from the geometry: no slider sets them directly, so they cannot be changed here.\nThe ones that check a requirement (R…) are shown in the 3D viewer by default; tick others to watch them.\nA parameter change can move them: rebuild and see what changed (marked amber).\nTo make one adjustable, ask Claude to turn it into a parameter."}>
          <Info className="size-3 cursor-default" aria-label="About measured dimensions" />
        </Tip>
      </div>
      {expanded && (
        <div className="mt-1 flex flex-col gap-0.5" onMouseLeave={() => setHover(null)}>
          <div className="flex justify-end gap-2 text-[10px] text-muted-foreground">
            <button type="button" className="hover:text-foreground hover:underline" onClick={() => setShown(targets, true)}>show all</button>
            <button type="button" className="hover:text-foreground hover:underline" onClick={() => setShown(targets, false)}>hide all</button>
          </div>
          {dims.map((d) => {
            const target = dimTarget(d);
            const was = st.changed[dimKey(d)];
            const name = dimTitle(d) ?? (d.kind === "diameter" ? "holes" : "dimension");
            return (
              <Hoverable key={dimKey(d)} target={target} active>
                <div className="flex items-center gap-1.5 text-[11px]">
                  <Tip content="Measured from the model, not a parameter: set by the geometry, so it cannot be changed directly.">
                    <Lock className="size-2.5 shrink-0 text-muted-foreground/70" aria-label="not a parameter" />
                  </Tip>
                  <span className="min-w-0 flex-1 truncate font-mono" title={name}>
                    {parts.size > 1 ? `${d.part}: ` : ""}
                    {name}
                  </span>
                  {d.requirement && (
                    <Tip content={reqText(d.requirement) ?? `Requirement ${d.requirement}`}>
                      <span className="shrink-0 rounded bg-muted px-1 text-[9px] text-muted-foreground">{d.requirement}</span>
                    </Tip>
                  )}
                  <span className={cn("shrink-0 font-mono tabular-nums", was !== undefined && "text-warn")}>{d.text}</span>
                  {was !== undefined && <span className="shrink-0 text-[10px] text-warn">was {fmtNum(was, 2)}</span>}
                  <LineToggle target={target} lines={[d]} shown={isShown(st, target)} label={name} />
                </div>
              </Hoverable>
            );
          })}
        </div>
      )}
    </div>
  );
}
