// App state: config, project list, the selected project's detail, build/run activity.
// Files on disk are the only state (CLAUDE.md): everything here is re-read from the API on
// SSE `project_changed`, so edits from VS Code or Claude show up without a reload.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";
import { useEvent } from "@/lib/events";
import { buildErrorLine } from "@/lib/utils";
import type {
  AppConfig,
  BuildError,
  BuildProgressEvent,
  ClaudeInfo,
  ProjectChangedEvent,
  ProjectDetail,
  ProjectSummary,
  RunEvent,
  RunLogEvent,
} from "@/lib/types";

export interface BuildState {
  id: string;
  running: boolean;
  stages: string[];
  status?: string;
  error?: BuildError | string | null;
}

export interface RunState {
  id: string;
  slug: string;
  status: string;
  events: RunEvent[];
}

interface Toast {
  id: number;
  kind: "error" | "info";
  text: string;
}

interface Store {
  config: AppConfig | null;
  claude: ClaudeInfo | null;
  projects: ProjectSummary[];
  slug: string | null;
  select: (slug: string | null) => void;
  detail: ProjectDetail | null;
  detailError: string | null;
  /** Bumped on every reload of the selected project: cache-buster for images and scene. */
  version: number;
  /** Bumped when the viewer scene should be fetched again. */
  sceneVersion: number;
  reloadDetail: () => Promise<void>;
  reloadProjects: () => Promise<void>;
  builds: Record<string, BuildState>;
  run: RunState | null;
  setRun: (run: RunState | null) => void;
  logOpen: boolean;
  setLogOpen: (open: boolean) => void;
  toasts: Toast[];
  notify: (text: string, kind?: "error" | "info") => void;
  /** Run an API action; errors become a toast. Returns undefined on failure. */
  act: <T>(fn: () => Promise<T>, success?: string) => Promise<T | undefined>;
}

const Ctx = createContext<Store | null>(null);

export function useStore(): Store {
  const s = useContext(Ctx);
  if (!s) throw new Error("useStore outside StoreProvider");
  return s;
}

function slugFromHash(): string | null {
  const m = window.location.hash.match(/^#\/p\/([^/?]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [claude, setClaude] = useState<ClaudeInfo | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [slug, setSlug] = useState<string | null>(slugFromHash());
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [sceneVersion, setSceneVersion] = useState(0);
  const [builds, setBuilds] = useState<Record<string, BuildState>>({});
  const [run, setRun] = useState<RunState | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const slugRef = useRef(slug);
  slugRef.current = slug;
  const toastId = useRef(0);

  const notify = useCallback((text: string, kind: "error" | "info" = "info") => {
    const id = ++toastId.current;
    setToasts((t) => [...t, { id, kind, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 9000 : 3500);
  }, []);

  const act = useCallback(
    async <T,>(fn: () => Promise<T>, success?: string) => {
      try {
        const out = await fn();
        if (success) notify(success);
        return out;
      } catch (e) {
        notify(e instanceof Error ? e.message : String(e), "error");
        return undefined;
      }
    },
    [notify],
  );

  const reloadProjects = useCallback(async () => {
    try {
      setProjects(await api.projects());
    } catch {
      /* backend down: the connection dot shows it */
    }
  }, []);

  const reloadDetail = useCallback(async () => {
    const s = slugRef.current;
    if (!s) {
      setDetail(null);
      return;
    }
    try {
      const d = await api.project(s);
      if (slugRef.current !== s) return;
      setDetail(d);
      setDetailError(null);
      setVersion((v) => v + 1);
    } catch (e) {
      if (slugRef.current !== s) return;
      setDetail(null);
      setDetailError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const select = useCallback((next: string | null) => {
    window.location.hash = next ? `#/p/${encodeURIComponent(next)}` : "";
  }, []);

  useEffect(() => {
    const onHash = () => setSlug(slugFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.config().then(setConfig).catch(() => undefined);
    api.claude().then(setClaude).catch(() => undefined);
    reloadProjects();
  }, [reloadProjects]);

  // Selecting a project: load it, its scene, and an active (or the latest) Claude run.
  useEffect(() => {
    setDetail(null);
    setDetailError(null);
    if (!slug) return;
    let alive = true;
    reloadDetail().then(() => setSceneVersion((v) => v + 1));
    api
      .runs(slug)
      .then(async (list) => {
        const latest = list[0];
        if (!alive || !latest) {
          if (alive) setRun(null);
          return;
        }
        const full = await api.run(slug, latest.id);
        if (!alive) return;
        setRun({ id: full.id, slug, status: full.status, events: full.log ?? [] });
        if (full.status === "running" || full.status === "cancelling") setLogOpen(true);
      })
      .catch(() => alive && setRun(null));
    return () => {
      alive = false;
    };
  }, [slug, reloadDetail]);

  // --- live sync ------------------------------------------------------------------------

  const pending = useRef<number | null>(null);
  useEvent<ProjectChangedEvent>("project_changed", (ev) => {
    if (pending.current) window.clearTimeout(pending.current);
    pending.current = window.setTimeout(() => {
      reloadProjects();
    }, 150);
    if (ev.slug === slugRef.current) {
      reloadDetail();
      // A new scene arrives with every build (output/viewer/scene.json).
      if (ev.files.some((f) => f.includes("viewer/scene.json")) || ev.areas.includes("output"))
        setSceneVersion((v) => v + 1);
    }
  });

  useEvent<BuildProgressEvent>("build_progress", (ev) => {
    setBuilds((b) => {
      const cur = b[ev.slug];
      if (ev.phase === "started") return { ...b, [ev.slug]: { id: ev.build_id, running: true, stages: [] } };
      const base = cur && cur.id === ev.build_id ? cur : { id: ev.build_id, running: true, stages: [] };
      if (ev.phase === "stage")
        return { ...b, [ev.slug]: { ...base, stages: [...base.stages, ev.stage ?? "?"] } };
      return {
        ...b,
        [ev.slug]: { ...base, running: false, status: ev.status, error: ev.error ?? null },
      };
    });
    if (ev.phase === "started" || ev.phase === "finished") reloadProjects();
    if (ev.slug === slugRef.current) {
      // The scene is written before renders and checks: show the new model early.
      if (ev.phase === "stage" && ev.stage === "scene") setSceneVersion((v) => v + 1);
      if (ev.phase === "finished") {
        reloadDetail();
        setSceneVersion((v) => v + 1);
        if (ev.status === "failed") notify(`Build failed: ${buildErrorLine(ev.error) || "see report"}`, "error");
      }
    }
  });

  useEvent<RunLogEvent>("run_log", (ev) => {
    const e = ev.event;
    setRun((r) => {
      if (!r || r.id !== ev.run_id) {
        if (ev.slug !== slugRef.current) return r;
        return { id: ev.run_id, slug: ev.slug, status: "running", events: [e] };
      }
      if (r.events.some((x) => x.seq === e.seq)) return r;
      return {
        ...r,
        status: e.kind === "status" && e.status ? e.status : r.status,
        events: [...r.events, e],
      };
    });
    if (e.kind === "status") {
      reloadProjects();
      api.claude().then(setClaude).catch(() => undefined);
      if (ev.slug === slugRef.current) {
        if (e.status === "running") setLogOpen(true);
        if (e.status !== "running" && e.status !== "cancelling") {
          reloadDetail();
          setSceneVersion((v) => v + 1);
        }
      }
    }
  });

  const value = useMemo<Store>(
    () => ({
      config,
      claude,
      projects,
      slug,
      select,
      detail,
      detailError,
      version,
      sceneVersion,
      reloadDetail,
      reloadProjects,
      builds,
      run,
      setRun,
      logOpen,
      setLogOpen,
      toasts,
      notify,
      act,
    }),
    [config, claude, projects, slug, select, detail, detailError, version, sceneVersion,
      reloadDetail, reloadProjects, builds, run, logOpen, toasts, notify, act],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
