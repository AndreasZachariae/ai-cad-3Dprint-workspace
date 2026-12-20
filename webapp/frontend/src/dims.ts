// Dimension lines with parameter names (D-052): the dims of the open project (loaded with the
// scene by CadViewer), the parameter under the mouse (parameter panel or a label in the
// viewer) and a "jump to this parameter" request from a label click. Not persisted.
import { useSyncExternalStore } from "react";
import type { SceneDim } from "@/lib/types";

interface DimsState {
  slug: string | null;
  dims: SceneDim[];
  hover: string | null;
  focus: { param: string; at: number } | null;
}

let state: DimsState = { slug: null, dims: [], hover: null, focus: null };
const listeners = new Set<() => void>();

function set(patch: Partial<DimsState>): void {
  state = { ...state, ...patch };
  for (const l of listeners) l();
}

export const setDims = (slug: string | null, dims: SceneDim[]) => set({ slug, dims });
export const setHoverParam = (hover: string | null) => {
  if (state.hover !== hover) set({ hover });
};
export const focusParam = (param: string) => set({ focus: { param, at: Date.now() } });

export function useDims(): DimsState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
