// One EventSource on /api/events for the whole app (decisions D-040). Components subscribe
// to the named events; the browser reconnects on its own after a backend restart.
import { useEffect, useRef, useState } from "react";

type Handler = (data: unknown) => void;

const handlers = new Map<string, Set<Handler>>();
const names = ["hello", "project_changed", "build_progress", "run_log"];
let source: EventSource | null = null;
const connListeners = new Set<(ok: boolean) => void>();
let connected = false;

function setConnected(ok: boolean) {
  connected = ok;
  for (const l of connListeners) l(ok);
}

function ensureSource() {
  if (source) return;
  source = new EventSource("/api/events");
  source.onopen = () => setConnected(true);
  source.onerror = () => setConnected(false);
  for (const name of names) {
    source.addEventListener(name, (ev) => {
      let data: unknown = null;
      try {
        data = JSON.parse((ev as MessageEvent).data);
      } catch {
        data = (ev as MessageEvent).data;
      }
      for (const h of handlers.get(name) ?? []) h(data);
    });
  }
}

export function subscribe(name: string, handler: Handler): () => void {
  ensureSource();
  if (!handlers.has(name)) handlers.set(name, new Set());
  handlers.get(name)!.add(handler);
  return () => handlers.get(name)!.delete(handler);
}

/** Subscribe to one SSE event; the latest handler is always used. */
export function useEvent<T>(name: string, handler: (data: T) => void): void {
  const ref = useRef(handler);
  ref.current = handler;
  useEffect(() => subscribe(name, (d) => ref.current(d as T)), [name]);
}

export function useConnected(): boolean {
  const [ok, setOk] = useState(connected);
  useEffect(() => {
    ensureSource();
    connListeners.add(setOk);
    return () => {
      connListeners.delete(setOk);
    };
  }, []);
  return ok;
}
