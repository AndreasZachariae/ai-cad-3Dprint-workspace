// Viewer toggles shared by the toolbar, the inputs list and the viewer (kept in localStorage).
import { useSyncExternalStore } from "react";

export type ViewMode = "design" | "print";
export type ViewerTab = "3d" | "drawing" | "renders";

export interface ViewerPrefs {
  mode: ViewMode;
  bed: boolean;
  overhangs: boolean;
  refs: boolean;
  hiddenRefs: string[];
  tab: ViewerTab;
  /** Dimension lines with parameter names (design view, D-052). */
  dims: boolean;
}

const KEY = "cad.viewerPrefs";
const defaults: ViewerPrefs = { mode: "design", bed: true, overhangs: true, refs: true, hiddenRefs: [], tab: "3d", dims: true };

let state: ViewerPrefs = (() => {
  try {
    return { ...defaults, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return defaults;
  }
})();
const listeners = new Set<() => void>();

export function setPrefs(patch: Partial<ViewerPrefs>): void {
  state = { ...state, ...patch };
  localStorage.setItem(KEY, JSON.stringify(state));
  for (const l of listeners) l();
}

export function useViewerPrefs() {
  const s = useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
  return {
    ...s,
    set: setPrefs,
    toggleRef: (name: string) =>
      setPrefs({
        hiddenRefs: s.hiddenRefs.includes(name)
          ? s.hiddenRefs.filter((n) => n !== name)
          : [...s.hiddenRefs, name],
      }),
  };
}
