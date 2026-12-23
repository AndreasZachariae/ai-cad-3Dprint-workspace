// three-cad-viewer in a resizable pane (spec §13.3 "Viewer", decisions D-014).
//
// The scene (output/viewer/scene.json, cadlib.tessellate) holds two groups:
//   /Group/design/<part>, /Group/design/refs/<file>        parts as assembled, ghost refs
//   /Group/print/<part>/{<part>,overhangs,bed,volume}      print orientation on the bed
// The view mode renders one of the two groups (so camera, grid and bounds fit it); bed,
// overhangs and refs are leaf visibility states, toggled without re-rendering.
// Setup follows OCP CAD Viewer's own host (ocp-viewer-core page.js / render.js): one
// Display + Viewer, `clear()` + `render()` per scene, camera carried over on a rebuild.
import { useEffect, useRef, useState } from "react";
import { Display, Viewer, type Shapes, type VisibilityState } from "three-cad-viewer";
import "three-cad-viewer/css";
import { setDims } from "@/dims";
import { fileUrl } from "@/lib/api";
import type { SceneDim } from "@/lib/types";
import { useTheme } from "@/theme";
import type { ViewMode } from "@/viewerPrefs";

/** Camera state for overlays: column-major view-projection matrix and the canvas rect. */
export interface Projection {
  matrix: number[];
  rect: DOMRect;
  key: string;
}

export interface ViewerHandle {
  setTool: (name: "distance" | "properties", on: boolean) => void;
  setClip: (on: boolean) => void;
  setView: (dir: string) => void;
  /** The current camera, for the dimension overlay; null before the first render. */
  projection: () => Projection | null;
  /** Called right after every frame the viewer paints (same task as the WebGL draw), so an
   * overlay can follow the camera without lagging a frame behind (D-057). Returns an
   * unsubscribe function. */
  onRender: (cb: () => void) => () => void;
}

function multiply(a: ArrayLike<number>, b: ArrayLike<number>): number[] {
  // Column-major 4×4 product a·b (three.js Matrix4.elements layout).
  const out = new Array<number>(16);
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++) {
      let sum = 0;
      for (let k = 0; k < 4; k++) sum += a[k * 4 + r] * b[c * 4 + k];
      out[c * 4 + r] = sum;
    }
  return out;
}

interface Props {
  slug: string;
  sceneVersion: number;
  mode: ViewMode;
  bed: boolean;
  overhangs: boolean;
  refs: boolean;
  hiddenRefs: string[];
  onHandle: (h: ViewerHandle | null) => void;
  onToolChange: (tool: string | null) => void;
  onTabChange: (tab: string) => void;
  onStatus: (s: "loading" | "empty" | "ready" | "error", message?: string) => void;
}

const TOOLBAR_RESERVE = 0; // measured from the DOM (see reserved()), like ocp-viewer-core

type Node = Shapes & { parts?: Node[]; id: string; name: string; state?: VisibilityState };

function subScene(scene: Node, mode: ViewMode): Node {
  const group = scene.parts?.find((p) => p.name === mode);
  const out: Node = { ...scene, parts: group ? [group] : [] };
  delete (out as Partial<Node>).bb; // let the viewer compute bounds of what is shown
  return out;
}

function desiredStates(
  states: Record<string, VisibilityState>,
  p: Pick<Props, "mode" | "bed" | "overhangs" | "refs" | "hiddenRefs">,
): Record<string, VisibilityState> {
  const next: Record<string, VisibilityState> = {};
  for (const [path, [mesh, edges]] of Object.entries(states)) {
    let show = true;
    const seg = path.split("/");
    if (p.mode === "design" && seg[2] === "design" && seg[3] === "refs") {
      show = p.refs && !p.hiddenRefs.includes(seg[4]);
    } else if (p.mode === "print" && seg[2] === "print" && seg.length === 5) {
      if (seg[4] === "bed" || seg[4] === "volume") show = p.bed;
      if (seg[4] === "overhangs") show = p.overhangs;
    }
    const m = mesh === 3 ? 3 : show ? 1 : 0;
    const e = edges === 3 ? 3 : show ? 1 : 0;
    if (m !== mesh || e !== edges) next[path] = [m, e] as VisibilityState;
  }
  return next;
}

export function CadViewer(props: Props) {
  const host = useRef<HTMLDivElement>(null);
  const viewerRef = useRef<Viewer | null>(null);
  const displayRef = useRef<Display | null>(null);
  const sceneRef = useRef<{ slug: string; text: string; data: Node } | null>(null);
  const renderedRef = useRef<{ slug: string; mode: ViewMode } | null>(null);
  const propsRef = useRef(props);
  propsRef.current = props;
  const [renderTick, setRenderTick] = useState(0);
  const { theme } = useTheme();
  const themeRef = useRef(theme);
  themeRef.current = theme;

  const size = () => {
    const el = host.current!;
    const r = el.getBoundingClientRect();
    const canvas = el.querySelector(".tcv_cad_view_glass, .tcv_cad_view");
    let reserved = TOOLBAR_RESERVE;
    if (canvas) reserved = Math.max(0, Math.round(canvas.getBoundingClientRect().top - r.top));
    else reserved = 48;
    return { width: Math.max(300, Math.floor(r.width) - 4), height: Math.max(200, Math.floor(r.height) - reserved - 4) };
  };

  // Create Display + Viewer once.
  useEffect(() => {
    const el = host.current!;
    const { width, height } = size();
    const displayOptions = {
      cadWidth: width,
      height,
      treeWidth: 220,
      theme: themeRef.current,
      pinning: false,
      glass: true,
      tools: true,
      measureTools: true,
      selectTool: false,
      explodeTool: false,
      zscaleTool: false,
      zebraTool: false,
      studioTool: false,
      externalMeasurementBackend: false,
    };
    const display = new Display(el, displayOptions);
    // The constructor takes the display options (as ocp-viewer-core passes them).
    const viewer = new Viewer(display, displayOptions as never, null, null);
    displayRef.current = display;
    viewerRef.current = viewer;
    // three-cad-viewer calls onAfterRender at the end of each paint (it survives clear()).
    const renderListeners = new Set<() => void>();
    viewer.onAfterRender = () => {
      for (const cb of renderListeners) {
        try {
          cb();
        } catch (e) {
          console.error(e);
        }
      }
    };
    propsRef.current.onHandle({
      setTool: (name, on) => {
        if (viewer.ready) display.setTool(name, on);
      },
      setClip: (on) => {
        if (viewer.ready) viewer.setActiveTab(on ? "clip" : "tree");
      },
      setView: (dir) => viewer.ready && viewer.setView(dir, true),
      projection: () => {
        if (!viewer.ready) return null;
        const camera = viewer.rendered.camera.getCamera();
        // The WebGL canvas is the largest canvas (the orientation marker has its own).
        let canvas: HTMLCanvasElement | null = null;
        for (const c of Array.from(el.querySelectorAll("canvas")))
          if (!canvas || c.clientWidth * c.clientHeight > canvas.clientWidth * canvas.clientHeight) canvas = c;
        if (!canvas) return null;
        const matrix = multiply(camera.projectionMatrix.elements, camera.matrixWorldInverse.elements);
        const rect = canvas.getBoundingClientRect();
        const key = matrix.map((v) => v.toFixed(5)).join(",") + `|${rect.left},${rect.top},${rect.width},${rect.height}`;
        return { matrix, rect, key };
      },
      onRender: (cb) => {
        renderListeners.add(cb);
        return () => renderListeners.delete(cb);
      },
    });

    // ViewerState survives clear(): subscribe once.
    const unsubs = [
      viewer.state.subscribe("activeTool", (c) => propsRef.current.onToolChange((c.new as string | null) ?? null)),
      viewer.state.subscribe("activeTab", (c) => propsRef.current.onTabChange(String(c.new))),
    ];

    let raf = 0;
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (!viewer.ready) return;
        const s = size();
        viewer.resizeCadView(s.width, 220, s.height, true);
      });
    });
    ro.observe(el);
    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      for (const u of unsubs) u();
      viewer.onAfterRender = null;
      renderListeners.clear();
      propsRef.current.onHandle(null);
      try {
        viewer.dispose();
      } catch {
        /* already gone */
      }
      display.dispose();
      el.innerHTML = "";
      viewerRef.current = null;
      displayRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Fetch the scene on project change and on every new build.
  useEffect(() => {
    let alive = true;
    const { slug } = props;
    if (sceneRef.current?.slug !== slug) props.onStatus("loading");
    fetch(`/api/projects/${encodeURIComponent(slug)}/scene`, { cache: "no-store" })
      .then(async (res) => {
        if (!alive) return;
        if (res.status === 404) {
          sceneRef.current = null;
          viewerRef.current?.clear();
          renderedRef.current = null;
          setDims(slug, []);
          props.onStatus("empty");
          return;
        }
        // Dimension lines with parameter names (D-052); absent before the first build with it.
        fetch(fileUrl(slug, "output/viewer/dims.json"), { cache: "no-store" })
          .then((r) => (r.ok ? r.json() : { dims: [] }))
          .then((d: { dims?: SceneDim[] }) => alive && setDims(slug, d.dims ?? []))
          .catch(() => alive && setDims(slug, []));
        if (!res.ok) throw new Error(`scene: ${res.status}`);
        const text = await res.text();
        if (!alive) return;
        if (sceneRef.current?.slug === slug && sceneRef.current.text === text) return; // unchanged
        sceneRef.current = { slug, text, data: JSON.parse(text) };
        setRenderTick((t) => t + 1);
      })
      .catch((e) => alive && props.onStatus("error", String(e)));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.slug, props.sceneVersion]);

  // Render when the scene or the view mode changes.
  useEffect(() => {
    const viewer = viewerRef.current;
    const scene = sceneRef.current;
    if (!viewer || !scene || scene.slug !== props.slug) return;
    const prev = renderedRef.current;
    const keepCamera = viewer.ready && prev?.slug === props.slug && prev.mode === props.mode;
    const camera = keepCamera
      ? {
          position: viewer.getCameraPosition() as [number, number, number],
          quaternion: viewer.getCameraQuaternion(),
          target: viewer.getCameraTarget(),
          zoom: viewer.getCameraZoom(),
        }
      : {};
    const tool = viewer.ready ? viewer.state.get("activeTool") : null;
    try {
      if (viewer.ready) viewer.clear();
      viewer.render(
        subScene(scene.data, props.mode),
        {
          ambientIntensity: 1.0,
          directIntensity: 1.1,
          metalness: 0.3,
          roughness: 0.65,
          edgeColor: 0x707070,
          defaultOpacity: 0.5,
          normalLen: 0,
        },
        // centerGrid: the XY grid lies in z = 0 through the origin, where the parts stand.
        // three-cad-viewer's default draws it as a floor half the grid size lower, so every
        // model looked like it floated above it.
        { up: "Z", axes: false, axes0: true, grid: [true, false, false], centerGrid: true, ortho: true, collapse: 1, ...camera },
      );
      viewer.setTheme(themeRef.current);
      viewer.glassMode(true);
      const s = size(); // the pane may have changed size since the Display was built
      viewer.resizeCadView(s.width, 220, s.height, true);
      renderedRef.current = { slug: props.slug, mode: props.mode };
      const states = desiredStates(viewer.getStates(), propsRef.current);
      if (Object.keys(states).length) viewer.setStates(states);
      if (tool === "distance" || tool === "properties") displayRef.current?.setTool(tool, true);
      propsRef.current.onToolChange(viewer.state.get("activeTool") as string | null);
      props.onStatus("ready");
    } catch (e) {
      console.error(e);
      props.onStatus("error", e instanceof Error ? e.message : String(e));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [renderTick, props.mode]);

  // Visibility toggles without re-rendering.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!viewer?.ready) return;
    const states = desiredStates(viewer.getStates(), props);
    if (Object.keys(states).length) viewer.setStates(states);
  }, [props.bed, props.overhangs, props.refs, props.hiddenRefs, props.mode, renderTick, props]);

  // Colour theme switched in the toolbar (or by the system while it follows the system).
  useEffect(() => {
    viewerRef.current?.setTheme(theme);
  }, [theme]);

  return <div ref={host} className="cad-host relative isolate h-full w-full overflow-hidden" data-testid="cad-viewer" />;
}
