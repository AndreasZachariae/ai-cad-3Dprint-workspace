// Dimension lines (D-052, D-057): the dims of the open project (loaded with the scene by
// CadViewer), which of them the viewer draws, the line under the mouse (a panel row or a
// label in the viewer), a "jump to this row" request from a label click, and the values the
// lines had before the last rebuild, so the side effects of a change are visible.
//
// A target is what a panel row stands for: a parameter (`p:<name>`, all its lines) or one
// measured dimension without a parameter (`d:<part>/<name>`). Parameter lines and measured
// lines that check a requirement are shown by default, other measured ones once ticked; the
// ticks are kept per project in localStorage (a view setting, like the viewer toggles: not
// project state).
import { useSyncExternalStore } from "react";
import type { SceneDim } from "@/lib/types";

export type DimTarget = string;

export const dimKey = (d: SceneDim): string => `${d.part}/${d.name}`;
export const paramTarget = (name: string): DimTarget => `p:${name}`;
export const dimTarget = (d: SceneDim): DimTarget => (d.param ? paramTarget(d.param) : `d:${dimKey(d)}`);

/** Names the build made up (`dim_5`, `hole_d4_65`) say nothing; a real name does. */
export function dimTitle(d: SceneDim): string | null {
  if (/^(dim_\d+|hole_d[\d_]+)$/.test(d.name)) return null;
  return d.name;
}

/** A parameter that sets a line only indirectly: "34 (gap)", the line is not the value. */
export function isIndirect(d: SceneDim): boolean {
  return Boolean(d.param) && d.param_value !== null && Math.abs(d.param_value - d.value) > 0.005;
}

interface DimsState {
  slug: string | null;
  dims: SceneDim[];
  hover: DimTarget | null;
  focus: { target: DimTarget; at: number } | null;
  /** Explicit ticks that differ from the default (see `defaultShown`). */
  shown: Record<DimTarget, boolean>;
  /** Value before the last rebuild, per dim key, for lines whose value changed. */
  changed: Record<string, number>;
}

const STORAGE = "cad.dimsShown.";
let state: DimsState = { slug: null, dims: [], hover: null, focus: null, shown: {}, changed: {} };
const listeners = new Set<() => void>();

function set(patch: Partial<DimsState>): void {
  state = { ...state, ...patch };
  for (const l of listeners) l();
}

function loadShown(slug: string): Record<DimTarget, boolean> {
  try {
    const data = JSON.parse(localStorage.getItem(STORAGE + slug) ?? "{}");
    return data && typeof data === "object" ? data : {};
  } catch {
    return {};
  }
}

export function setDims(slug: string | null, dims: SceneDim[]): void {
  if (slug !== state.slug) {
    set({ slug, dims, hover: null, focus: null, shown: slug ? loadShown(slug) : {}, changed: {} });
    return;
  }
  // The same scene fetched again (a build sends "scene" and "finished"): keep the deltas.
  if (JSON.stringify(dims) === JSON.stringify(state.dims)) return;
  const before = new Map(state.dims.map((d) => [dimKey(d), d.value]));
  const changed: Record<string, number> = {};
  for (const d of dims) {
    const old = before.get(dimKey(d));
    if (old !== undefined && Math.abs(old - d.value) > 0.005) changed[dimKey(d)] = old;
  }
  set({ dims, changed });
}

/** Parameter lines and measured lines that check a requirement are on until unticked. */
function defaultShown(s: Pick<DimsState, "dims">, target: DimTarget): boolean {
  if (target.startsWith("p:")) return true;
  return s.dims.some((d) => !d.param && d.requirement && dimTarget(d) === target);
}

export function isShown(s: Pick<DimsState, "shown" | "dims">, target: DimTarget): boolean {
  return s.shown[target] ?? defaultShown(s, target);
}

export function setShown(targets: DimTarget[], on: boolean): void {
  const shown = { ...state.shown };
  for (const t of targets) {
    if (on === defaultShown(state, t)) delete shown[t];
    else shown[t] = on;
  }
  if (state.slug) {
    if (Object.keys(shown).length) localStorage.setItem(STORAGE + state.slug, JSON.stringify(shown));
    else localStorage.removeItem(STORAGE + state.slug);
  }
  set({ shown });
}

export const setHover = (hover: DimTarget | null) => {
  if (state.hover !== hover) set({ hover });
};
export const focusTarget = (target: DimTarget) => set({ focus: { target, at: Date.now() } });

export function useDims(): DimsState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
