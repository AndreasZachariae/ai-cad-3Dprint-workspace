// Dimension lines with names over the 3D viewer (D-052, D-057). The lines come from
// critical_dims() in model.py (output/viewer/dims.json, design coordinates). SVG on top of
// the canvas, so the labels stay sharp, readable and clickable at any zoom.
//
// Which lines: the ones ticked in the Parameters panel (by default parameters and measured
// dimensions that check a requirement) plus the one under the mouse. React renders the elements and their
// styles; their positions are written directly into the DOM by redraw(), which runs in the
// same task as the viewer's own WebGL paint (ViewerHandle.onRender) — so the lines move with
// the model instead of trailing it by a React render — and after every React commit.
import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { dimKey, dimTarget, dimTitle, focusTarget, isIndirect, isShown, setHover, useDims } from "@/dims";
import type { SceneDim } from "@/lib/types";
import { cn, fmtNum } from "@/lib/utils";
import type { Projection, ViewerHandle } from "./CadViewer";

type V3 = [number, number, number];
type P2 = [number, number];

interface Props {
  handle: ViewerHandle | null;
  slug: string;
  /** Design view, 3D tab, model ready. */
  active: boolean;
  /** The Dims toggle: the ticked lines; otherwise only the one under the mouse. */
  master: boolean;
}

interface Frame {
  proj: Projection;
  box: DOMRect;
}

type Tone = "measured" | "param" | "hover";

const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: V3): V3 => {
  const n = Math.hypot(a[0], a[1], a[2]) || 1;
  return [a[0] / n, a[1] / n, a[2] / n];
};

function project(f: Frame, p: V3): P2 | null {
  const m = f.proj.matrix;
  const x = m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12];
  const y = m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13];
  const w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15];
  if (w <= 1e-9) return null; // behind a perspective camera
  const r = f.proj.rect;
  return [r.left - f.box.left + ((x / w + 1) / 2) * r.width, r.top - f.box.top + ((1 - y / w) / 2) * r.height];
}

/** The rim of a hole: a circle of `d/2` around `c` in the plane normal to `axis`. */
function circle(c: V3, axis: V3, d: number, n = 32): V3[] {
  const a = norm(axis);
  const helper: V3 = Math.abs(a[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0];
  const u = norm(cross(a, helper));
  const v = cross(a, u);
  const r = d / 2;
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = (2 * Math.PI * i) / n;
    return [c[0] + r * (Math.cos(t) * u[0] + Math.sin(t) * v[0]), c[1] + r * (Math.cos(t) * u[1] + Math.sin(t) * v[1]), c[2] + r * (Math.cos(t) * u[2] + Math.sin(t) * v[2])] as V3;
  });
}

function tone(k: Tone): string {
  return k === "hover" ? "text-orange-500" : k === "param" ? "text-primary" : "text-slate-500";
}

export function DimOverlay({ handle, slug, active, master }: Props) {
  const st = useDims();
  const box = useRef<HTMLDivElement>(null);
  const mine = active && st.slug === slug ? st.dims : [];
  const items = mine.filter((d) => {
    const t = dimTarget(d);
    return (master && isShown(st, t)) || st.hover === t;
  });
  const itemsRef = useRef(items);
  itemsRef.current = items;

  const redraw = useCallback(() => {
    const el = box.current;
    const list = itemsRef.current;
    if (!el || !handle || !list.length) return;
    const proj = handle.projection();
    if (!proj) {
      el.style.visibility = "hidden";
      return;
    }
    el.style.visibility = "";
    const f: Frame = { proj, box: el.getBoundingClientRect() };
    const groups = el.querySelectorAll<SVGGElement>("g[data-dim]");
    const labels = el.querySelectorAll<HTMLElement>("[data-dim-label]");
    const geos = list.map((d) => geometry(f, d));
    // Read every label width before writing any position (one layout per frame).
    const widths = Array.from(labels, (b, i) => b.offsetWidth || 7 * (list[i]?.text.length ?? 6) + 10);
    const spots = spread(geos.map((g, i) => (g ? { ...clampLabel(g.label, f), w: widths[i], align: g.align } : null)));
    geos.forEach((g, i) => {
      const grp = groups[i];
      const lab = labels[i];
      if (!grp || !lab) return;
      if (!g) {
        grp.style.display = "none";
        lab.style.display = "none";
        return;
      }
      grp.style.display = "";
      lab.style.display = "";
      writeGeometry(grp, g);
      const s = spots[i]!;
      lab.style.left = `${s.left}px`;
      lab.style.top = `${s.top}px`;
    });
  }, [handle]);

  // Every frame the viewer paints, and whenever the overlay box changes size.
  useEffect(() => {
    if (!handle) return;
    const off = handle.onRender(redraw);
    const ro = new ResizeObserver(redraw);
    if (box.current) ro.observe(box.current);
    return () => {
      off();
      ro.disconnect();
    };
  }, [handle, redraw]);
  // After every React commit (other lines, hover styles), before the browser paints.
  useLayoutEffect(redraw);

  const toneOf = (d: SceneDim): Tone => (st.hover === dimTarget(d) ? "hover" : d.param ? "param" : "measured");
  return (
    <div ref={box} className="pointer-events-none absolute inset-0 overflow-hidden" data-testid="dim-overlay">
      {items.length > 0 && (
        <svg className="absolute inset-0 h-full w-full">
          <defs>
            {(["measured", "param", "hover"] as const).map((k) => (
              <marker key={k} id={`dim-arrow-${k}`} viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse" className={tone(k)}>
                <path d="M0,1 L10,5 L0,9 z" fill="currentColor" />
              </marker>
            ))}
          </defs>
          {items.map((d) => {
            const k = toneOf(d);
            const faded = st.hover !== null && k !== "hover";
            const width = k === "hover" ? 2 : 1.3;
            return (
              <g key={dimKey(d)} data-dim className={cn(tone(k), faded && "opacity-30")} stroke="currentColor" fill="none">
                {d.kind === "linear" ? (
                  <>
                    <line data-r="e0" strokeWidth={0.8} strokeDasharray="3 2" opacity={0.7} />
                    <line data-r="e1" strokeWidth={0.8} strokeDasharray="3 2" opacity={0.7} />
                    <line data-r="line" strokeWidth={width} strokeDasharray={d.param ? undefined : "6 2"} markerStart={`url(#dim-arrow-${k})`} markerEnd={`url(#dim-arrow-${k})`} />
                  </>
                ) : (
                  <>
                    {(d.centers ?? []).map((_, i) => (
                      <polyline key={i} data-r={`ring${i}`} strokeWidth={width} />
                    ))}
                    <line data-r="leader" strokeWidth={1} />
                  </>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {items.map((d) => {
        const k = toneOf(d);
        const faded = st.hover !== null && k !== "hover";
        const target = dimTarget(d);
        const title = dimTitle(d);
        const was = st.changed[dimKey(d)];
        const label = d.param ? d.text : [title, d.text].filter(Boolean).join(" ");
        return (
          <button
            key={dimKey(d)}
            type="button"
            data-dim-label
            aria-label={label}
            className={cn(
              "pointer-events-auto absolute flex -translate-y-1/2 cursor-pointer items-center gap-1 rounded border bg-background/90 px-1 font-mono text-[11px] leading-4 whitespace-nowrap shadow-sm",
              k === "hover" ? "z-10 border-orange-500 font-semibold text-orange-600" : k === "param" ? "border-primary/40 text-primary" : "border-slate-400/60 border-dashed text-slate-600",
              d.kind === "linear" && "-translate-x-1/2",
              was !== undefined && k !== "hover" && "ring-2 ring-warn/60",
              faded && "opacity-40",
            )}
            title={labelTip(d, was)}
            onMouseEnter={() => setHover(target)}
            onMouseLeave={() => setHover(null)}
            onClick={() => focusTarget(target)}
          >
            {d.requirement && <span className="rounded bg-muted px-0.5 font-sans text-[9px] text-muted-foreground">{d.requirement}</span>}
            {label}
          </button>
        );
      })}
    </div>
  );
}

function labelTip(d: SceneDim, was: number | undefined): string {
  const lines: string[] = [];
  if (d.param) {
    lines.push(`Parameter ${d.param}: click to edit it.`);
    if (isIndirect(d)) lines.push(`${d.param} = ${fmtNum(d.param_value ?? 0, 2)} sets this line only indirectly: it measures ${fmtNum(d.value, 2)}.`);
  } else {
    lines.push(`${dimTitle(d) ?? "Dimension"}: measured from the model, not a parameter.`);
    lines.push("No slider sets it directly; it follows from the parameters. Click to find it in the panel.");
  }
  if (d.requirement) lines.push(`Requirement ${d.requirement}.`);
  if (was !== undefined) lines.push(`Changed by the last rebuild: was ${fmtNum(was, 2)}.`);
  return lines.join("\n");
}

/** Keep a label on the visible canvas (a line may run off it), clear of the viewer's tree
 * panel at the top left. */
function clampLabel(p: P2, f: Frame): { left: number; top: number } {
  const r = f.proj.rect;
  const x0 = r.left - f.box.left + 70; // centre of a label up to ~140 px wide
  const x1 = r.right - f.box.left - 70;
  const y0 = r.top - f.box.top + 12;
  const y1 = r.bottom - f.box.top - 12;
  return { left: Math.min(Math.max(p[0], x0), x1), top: Math.min(Math.max(p[1], y0), y1) };
}

/** Move a label down by one row while it covers an earlier one (at most 4 rows). */
function spread(labels: ({ left: number; top: number; w: number; align: "center" | "left" } | null)[]) {
  const H = 17;
  const boxes: [number, number, number, number][] = [];
  return labels.map((l) => {
    if (!l) return null;
    const x0 = l.align === "center" ? l.left - l.w / 2 : l.left;
    let top = l.top;
    for (let n = 0; n < 4; n++) {
      const hit = boxes.some(([a, b, c, d]) => x0 < c && x0 + l.w > a && top - H / 2 < d && top + H / 2 > b);
      if (!hit) break;
      top += H;
    }
    boxes.push([x0, top - H / 2, x0 + l.w, top + H / 2]);
    return { left: l.left, top };
  });
}

interface Geometry {
  ext: [P2, P2][];
  line: [P2, P2] | null;
  rings: P2[][];
  leader: [P2, P2] | null;
  label: P2;
  /** Centred on the dimension line, or starting at the end of a leader. */
  align: "center" | "left";
}

function geometry(f: Frame, d: SceneDim): Geometry | null {
  if (d.kind === "linear" && d.p1 && d.p2 && d.a && d.b) {
    const [p1, p2, a, b] = [d.p1, d.p2, d.a, d.b].map((p) => project(f, p));
    if (!p1 || !p2 || !a || !b) return null;
    return { ext: [[p1, a], [p2, b]], line: [a, b], rings: [], leader: null, label: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], align: "center" };
  }
  if (d.kind === "diameter" && d.centers?.length && d.axis && d.diameter) {
    const rings = d.centers.map((c) => circle(c, d.axis!, d.diameter!).map((p) => project(f, p)));
    if (rings.some((r) => r.some((p) => p === null))) return null;
    const ring = rings[0] as P2[];
    // Leader from the rim point furthest up-right on screen, out 22 px.
    const tip = ring.reduce((best, p) => (p[0] - p[1] > best[0] - best[1] ? p : best), ring[0]);
    const c = project(f, d.centers[0]);
    if (!c) return null;
    const dir = norm([tip[0] - c[0], tip[1] - c[1], 0]);
    const end: P2 = [tip[0] + dir[0] * 22, tip[1] + dir[1] * 22];
    return { ext: [], line: null, rings: rings as P2[][], leader: [tip, end], label: [end[0] + 2, end[1]], align: "left" };
  }
  return null;
}

const f1 = (n: number) => n.toFixed(1);

function setLine(el: Element | null, seg: [P2, P2] | null | undefined): void {
  if (!el || !seg) return;
  el.setAttribute("x1", f1(seg[0][0]));
  el.setAttribute("y1", f1(seg[0][1]));
  el.setAttribute("x2", f1(seg[1][0]));
  el.setAttribute("y2", f1(seg[1][1]));
}

/** Write a dimension's projected geometry into its SVG group (elements made by React). */
function writeGeometry(grp: SVGGElement, g: Geometry): void {
  const q = (r: string) => grp.querySelector(`[data-r="${r}"]`);
  setLine(q("e0"), g.ext[0]);
  setLine(q("e1"), g.ext[1]);
  setLine(q("line"), g.line);
  setLine(q("leader"), g.leader);
  g.rings.forEach((ring, i) => q(`ring${i}`)?.setAttribute("points", ring.map((p) => `${f1(p[0])},${f1(p[1])}`).join(" ")));
}
