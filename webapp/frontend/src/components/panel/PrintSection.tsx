// Print settings (spec §13.3): printer, material, orientation per part, with the auto
// suggestion + reason and flags for incompatible combinations (e.g. ASA/ABS on A1 mini).
import { TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { AppConfig, ReportCheck } from "@/lib/types";
import { useStore } from "@/store";
import { Button } from "../ui/button";
import { Input, Label, Select } from "../ui/input";
import { Section } from "../ui/section";
import { Tip } from "../ui/tooltip";

function localWarnings(config: AppConfig | null, printer: string, material: string): string[] {
  if (!config) return [];
  const m = config.materials.find((x) => x.id === material);
  const out: string[] = [];
  if (printer === "auto") {
    const ok = config.printers.filter((p) => p.materials.includes(material) && (!m?.enclosure_required || p.enclosed));
    if (!ok.length) out.push(`no configured printer supports ${material}`);
    return out;
  }
  const p = config.printers.find((x) => x.id === printer);
  if (p && m) {
    if (!p.materials.includes(m.id)) out.push(`${p.name} does not support ${m.id}`);
    if (m.enclosure_required && !p.enclosed) out.push(`${m.id} needs an enclosed printer; ${p.name} is open`);
  }
  return out;
}

const orientationLabel = (o: string) =>
  o === "auto" ? "auto" : o === "as-modeled" ? "as modeled" : o.replace("face:", "face ") + " down";

export function PrintSection() {
  const { detail, config, act, reloadDetail } = useStore();
  const pf = detail?.project;
  const parts = useMemo(
    () => detail?.report?.parts.map((p) => p.name) ?? detail?.summary.parts ?? [],
    [detail],
  );
  const [printer, setPrinter] = useState("auto");
  const [material, setMaterial] = useState("PLA");
  const [orient, setOrient] = useState<Record<string, string>>({});
  const [note, setNote] = useState("");

  const key = JSON.stringify(pf?.print);
  useEffect(() => {
    if (!pf) return;
    setPrinter(pf.print.printer);
    setMaterial(pf.print.material);
    setOrient(pf.print.orientation);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (!pf || !detail) return null;

  const current = (part: string) => orient[part] ?? "auto";
  const dirty =
    printer !== pf.print.printer ||
    material !== pf.print.material ||
    parts.some((p) => current(p) !== (pf.print.orientation[p] ?? "auto"));
  const warnings = dirty ? localWarnings(config, printer, material) : detail.warnings;
  const fits = new Map(
    (detail.report?.checks ?? [])
      .filter((c: ReportCheck) => c.id.startsWith("fits_printer:"))
      .map((c) => [c.part, c]),
  );

  const save = async () => {
    const orientation: Record<string, string | null> = {};
    for (const p of parts) {
      const v = current(p);
      if (v !== (pf.print.orientation[p] ?? "auto")) orientation[p] = v;
    }
    const out = await act(
      () =>
        api.patchProject(detail.slug, {
          print: {
            ...(printer !== pf.print.printer && { printer }),
            ...(material !== pf.print.material && { material }),
            ...(Object.keys(orientation).length && { orientation }),
          },
          note,
        }),
      "Print settings saved — rebuild or let Claude apply them",
    );
    if (out) {
      setNote("");
      reloadDetail();
    }
  };

  return (
    <Section title="Print">
      <div className="grid grid-cols-[64px_minmax(0,1fr)] items-center gap-x-2 gap-y-1">
        <Label htmlFor="pr-printer">Printer</Label>
        <Select className="w-full min-w-0" id="pr-printer" value={printer} onChange={(e) => setPrinter(e.target.value)}>
          <option value="auto">auto (smallest that fits)</option>
          {config?.printers.map((p) => {
            const bad = localWarnings(config, p.id, material).length > 0;
            return (
              <option key={p.id} value={p.id}>
                {p.name} {p.volume_mm.map((v) => v.toFixed(0)).join("×")}{bad ? ` — not for ${material}` : ""}
              </option>
            );
          })}
        </Select>
        <Label htmlFor="pr-material">Material</Label>
        <Select className="w-full min-w-0" id="pr-material" value={material} onChange={(e) => setMaterial(e.target.value)}>
          {config?.materials.map((m) => {
            const bad = localWarnings(config, printer, m.id).length > 0;
            return (
              <option key={m.id} value={m.id}>
                {m.id}{m.enclosure_required ? " (enclosure)" : ""}{bad ? " — incompatible" : ""}
              </option>
            );
          })}
        </Select>
        {parts.map((part) => {
          const rp = detail.report?.parts.find((p) => p.name === part);
          const fit = fits.get(part);
          const chosen = rp?.orientation?.chosen;
          return (
            <div key={part} className="contents">
              <Label className="truncate" title={part}>{parts.length > 1 ? part : "Orientation"}</Label>
              <div className="flex min-w-0 flex-col gap-0.5">
                <Select className="w-full min-w-0" value={current(part)} onChange={(e) => setOrient({ ...orient, [part]: e.target.value })} aria-label={`Orientation of ${part}`}>
                  {(config?.orientations ?? ["auto"]).map((o) => (
                    <option key={o} value={o}>{orientationLabel(o)}{o === "auto" && chosen ? ` → ${orientationLabel(chosen)}` : ""}</option>
                  ))}
                </Select>
                {rp?.orientation && (
                  <Tip content={rp.orientation.rationale}>
                    <span className="cursor-default truncate text-[11px] text-muted-foreground">
                      → {orientationLabel(rp.orientation.chosen)}: {rp.orientation.rationale.split(";").slice(0, 2).join(";").replace(/^face:[^:]+:\s*/, "")}
                    </span>
                  </Tip>
                )}
                {fit && (
                  <span className={fit.status === "fail" ? "text-[11px] text-bad" : "text-[11px] text-muted-foreground"}>
                    printer: {String(fit.details.name ?? fit.details.id ?? "?")} {fit.status === "fail" ? `— ${fit.message}` : ""}
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {warnings.map((w) => (
        <p key={w} className="mt-1 flex items-center gap-1 text-[11px] text-warn">
          <TriangleAlert className="size-3" /> {w}
        </p>
      ))}
      {dirty && (
        <div className="mt-2 flex gap-1">
          <Input className="flex-1" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why? (optional note for Claude)" />
          <Button size="sm" onClick={save}>Save</Button>
          <Button size="sm" variant="outline" onClick={() => { setPrinter(pf.print.printer); setMaterial(pf.print.material); setOrient(pf.print.orientation); }}>Reset</Button>
        </div>
      )}
    </Section>
  );
}
