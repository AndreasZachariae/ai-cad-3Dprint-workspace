// Dimension lines with parameter names over the 3D viewer (D-052). The lines come from
// critical_dims() in model.py (output/viewer/dims.json, design coordinates); this overlay
// projects them with the viewer's camera and redraws only when the camera or the canvas
// moved. SVG on top of the canvas, so the labels stay sharp and readable at any zoom.
// Hovering a label highlights its parameter in the panel; a click jumps to its slider.
import { useEffect, useRef, useState } from "react";
import { focusParam, setHoverParam, useDims } from "@/dims";
import type { SceneDim } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { Projection, ViewerHandle } from "./CadViewer";

type V3 = [number, number, number];
type P2 = [number, number];

interface Props {
  handle: ViewerHandle | null;
  slug: string;
  /** Design view, 3D tab, model ready. */
  active: boolean;
  /** The Dims toggle: all lines; otherwise only the hovered parameter's. */
  showAll: boolean;
}

interface Frame {
  proj: Projection;
  box: DOMRect;
}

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

export function DimOverlay({ handle, slug, active, showAll }: Props) {
  const { dims, slug: dimsSlug, hover } = useDims();
  const box = useRef<HTMLDivElement>(null);
  const [frame, setFrame] = useState<Frame | null>(null);
  const shown = active && dimsSlug === slug ? dims.filter((d) => showAll || (hover !== null && d.param === hover)) : [];
  const any = shown.length > 0;

  useEffect(() => {
    if (!handle || !any) return;
    let raf = 0;
    let last = "";
    const tick = () => {
      const proj = handle.projection();
      const b = box.current?.getBoundingClientRect();
      if (proj && b) {
        const key = `${proj.key}|${b.left},${b.top},${b.width},${b.height}`;
        if (key !== last) {
          last = key;
          setFrame({ proj, box: b });
        }
      }
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [handle, any]);

  if (!any || !frame) return <div ref={box} className="pointer-events-none absolute inset-0" />;
  const items = shown.map((d) => ({ d, g: geometry(frame, d) })).filter((x) => x.g !== null) as { d: SceneDim; g: Geometry }[];
  const spots = spread(items.map(({ d, g }) => ({ ...clampLabel(g.label, frame), w: 7 * d.text.length + 10, align: g.align })));

  return (
    <div ref={box} className="pointer-events-none absolute inset-0 overflow-hidden" data-testid="dim-overlay">
      <svg className="absolute inset-0 h-full w-full">
        <defs>
          {(["plain", "param", "hover"] as const).map((k) => (
            <marker key={k} id={`dim-arrow-${k}`} viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse" className={tone(k)}>
              <path d="M0,1 L10,5 L0,9 z" fill="currentColor" />
            </marker>
          ))}
        </defs>
        {items.map(({ d, g }) => {
          const k = d.param && d.param === hover ? "hover" : d.param ? "param" : "plain";
          const dim = hover !== null && d.param !== hover;
          return (
            <g key={`${d.part}/${d.name}`} className={cn(tone(k), dim && "opacity-30")} stroke="currentColor" fill="none">
              {g.ext.map(([a, b], i) => (
                <line key={i} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} strokeWidth={0.8} strokeDasharray="3 2" opacity={0.7} />
              ))}
              {g.line && (
                <line x1={g.line[0][0]} y1={g.line[0][1]} x2={g.line[1][0]} y2={g.line[1][1]} strokeWidth={k === "hover" ? 2 : 1.3} markerStart={`url(#dim-arrow-${k})`} markerEnd={`url(#dim-arrow-${k})`} />
              )}
              {g.rings.map((ring, i) => (
                <polyline key={i} points={ring.map((p) => p.join(",")).join(" ")} strokeWidth={k === "hover" ? 2 : 1.3} />
              ))}
              {g.leader && <line x1={g.leader[0][0]} y1={g.leader[0][1]} x2={g.leader[1][0]} y2={g.leader[1][1]} strokeWidth={1} />}
            </g>
          );
        })}
      </svg>
      {items.map(({ d, g }, i) => {
        const k = d.param && d.param === hover ? "hover" : d.param ? "param" : "plain";
        const dim = hover !== null && d.param !== hover;
        return (
          <button
            key={`${d.part}/${d.name}`}
            type="button"
            className={cn(
              "absolute -translate-y-1/2 rounded border bg-background/90 px-1 font-mono text-[11px] leading-4 whitespace-nowrap shadow-sm",
              d.param ? "pointer-events-auto cursor-pointer" : "",
              k === "hover" ? "z-10 border-orange-500 font-semibold text-orange-600" : k === "param" ? "border-primary/40 text-primary" : "border-border text-muted-foreground",
              g.align === "center" && "-translate-x-1/2",
              dim && "opacity-40",
            )}
            style={{ left: spots[i].left, top: spots[i].top }}
            title={d.param ? `Parameter ${d.param}${d.requirement ? ` · ${d.requirement}` : ""}: click to edit it` : d.requirement ?? d.name}
            onMouseEnter={() => d.param && setHoverParam(d.param)}
            onMouseLeave={() => d.param && setHoverParam(null)}
            onClick={() => d.param && focusParam(d.param)}
            tabIndex={d.param ? 0 : -1}
          >
            {d.text}
          </button>
        );
      })}
    </div>
  );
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
function spread(labels: { left: number; top: number; w: number; align: "center" | "left" }[]) {
  const H = 17;
  const boxes: [number, number, number, number][] = [];
  return labels.map((l) => {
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

function tone(k: "plain" | "param" | "hover"): string {
  return k === "hover" ? "text-orange-500" : k === "param" ? "text-primary" : "text-muted-foreground";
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

