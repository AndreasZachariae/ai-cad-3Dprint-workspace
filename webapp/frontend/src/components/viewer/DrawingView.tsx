// Drawing tab (spec §13.3): the SVG technical drawing per part, pan with drag, zoom with the
// wheel (around the cursor), double-click or "Fit" to reset.
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { fileUrl } from "@/lib/api";
import { useStore } from "@/store";
import { Button } from "../ui/button";

export function DrawingView() {
  const { detail, version } = useStore();
  const drawings = detail?.report?.drawings ?? [];
  const [part, setPart] = useState<string | null>(null);
  const [t, setT] = useState({ x: 0, y: 0, k: 1 });
  const drag = useRef<{ x: number; y: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const current = drawings.find((d) => d.part === part) ?? drawings[0];
  useEffect(() => setT({ x: 0, y: 0, k: 1 }), [current?.file]);
  if (!detail || !current)
    return <Empty text="No drawing yet: build the project first." />;

  const zoom = (f: number, cx?: number, cy?: number) => {
    const r = box.current!.getBoundingClientRect();
    const px = (cx ?? r.left + r.width / 2) - r.left - r.width / 2;
    const py = (cy ?? r.top + r.height / 2) - r.top - r.height / 2;
    setT((s) => {
      const k = Math.min(40, Math.max(0.2, s.k * f));
      const ratio = k / s.k;
      return { k, x: px - (px - s.x) * ratio, y: py - (py - s.y) * ratio };
    });
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-8 shrink-0 items-center gap-1 border-b border-border px-2">
        {drawings.map((d) => (
          <Button key={d.part} size="sm" variant="toggle" on={d.part === current.part} onClick={() => setPart(d.part)}>
            {d.part}
          </Button>
        ))}
        <span className="flex-1" />
        <Button size="icon" variant="ghost" onClick={() => zoom(1 / 1.25)} aria-label="Zoom out"><ZoomOut /></Button>
        <span className="w-10 text-center text-[11px] tabular-nums text-muted-foreground">{Math.round(t.k * 100)}%</span>
        <Button size="icon" variant="ghost" onClick={() => zoom(1.25)} aria-label="Zoom in"><ZoomIn /></Button>
        <Button size="sm" variant="ghost" onClick={() => setT({ x: 0, y: 0, k: 1 })}><Maximize /> Fit</Button>
        <a className="text-[11px] text-muted-foreground hover:underline" href={fileUrl(detail.slug, current.file)} target="_blank" rel="noreferrer">open SVG</a>
      </div>
      <div
        ref={box}
        className="relative flex-1 cursor-grab overflow-hidden bg-white active:cursor-grabbing"
        onWheel={(e) => zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX, e.clientY)}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX - t.x, y: e.clientY - t.y };
          (e.target as HTMLElement).setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => drag.current && setT((s) => ({ ...s, x: e.clientX - drag.current!.x, y: e.clientY - drag.current!.y }))}
        onPointerUp={() => (drag.current = null)}
        onDoubleClick={() => setT({ x: 0, y: 0, k: 1 })}
        data-testid="drawing-view"
      >
        <img
          src={fileUrl(detail.slug, current.file, version)}
          alt={`Drawing of ${current.part}`}
          draggable={false}
          className="absolute inset-0 m-auto max-h-full max-w-full select-none"
          style={{ transform: `translate(${t.x}px, ${t.y}px) scale(${t.k})`, transformOrigin: "center" }}
        />
      </div>
    </div>
  );
}

export function Empty({ text }: { text: string }) {
  return <div className="flex h-full items-center justify-center p-6 text-xs text-muted-foreground">{text}</div>;
}
