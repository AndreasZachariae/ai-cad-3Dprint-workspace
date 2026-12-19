// Parameters (spec §13.3): sliders/number inputs from params.json → Rebuild runs `cad build`
// with the overrides saved in project.yaml (no Claude, D-037), progress via SSE.
import { Hammer, Loader2, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ParamSpec } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useStore } from "@/store";
import { Button } from "../ui/button";
import { Input, Select } from "../ui/input";
import { Section } from "../ui/section";
import { Slider } from "../ui/slider";
import { Tip } from "../ui/tooltip";

type Value = number | string | boolean;
const STAGES = ["load", "build", "analysis", "analyze", "export", "drawings", "scene", "render", "checks"];

export function ParamsSection() {
  const { detail, act, builds, reloadDetail, run } = useStore();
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
      <div className="flex flex-col gap-1">
        {schema.map((s) => (
          <ParamRow key={s.name} spec={s} value={values[s.name] ?? s.value} overridden={s.name in overrides} onChange={(v) => setValues({ ...values, [s.name]: v })} />
        ))}
      </div>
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
    </Section>
  );
}

function ParamRow({ spec, value, overridden, onChange }: { spec: ParamSpec; value: Value; overridden: boolean; onChange: (v: Value) => void }) {
  const label = (
    <Tip content={`${spec.doc || spec.name}\ndefault ${String(spec.default)}${spec.unit ? ` ${spec.unit}` : ""}${spec.min !== null ? ` · ${spec.min}…${spec.max}` : ""}`}>
      <span className={cn("w-[42%] shrink-0 cursor-default truncate font-mono text-[11px]", overridden && "text-primary")}>
        {spec.name}
      </span>
    </Tip>
  );
  if (spec.type === "bool")
    return (
      <label className="flex items-center gap-2">
        {label}
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
      </label>
    );
  if (spec.choices)
    return (
      <div className="flex items-center gap-2">
        {label}
        <Select className="flex-1" value={String(value)} onChange={(e) => onChange(spec.type === "str" ? e.target.value : Number(e.target.value))}>
          {spec.choices.map((c) => <option key={String(c)} value={String(c)}>{String(c)}</option>)}
        </Select>
      </div>
    );
  if (spec.type === "str")
    return (
      <div className="flex items-center gap-2">
        {label}
        <Input className="flex-1" value={String(value)} onChange={(e) => onChange(e.target.value)} />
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
    </div>
  );
}
