// Renders tab: the PNGs of the last build (iso, print with overhangs in red, views, drawings).
import { useState } from "react";
import { fileUrl } from "@/lib/api";
import { useStore } from "@/store";
import { Dialog } from "../ui/dialog";
import { Empty } from "./DrawingView";

export function RendersView() {
  const { detail, version } = useStore();
  const [open, setOpen] = useState<string | null>(null);
  const renders = (detail?.report?.renders ?? []).filter((p) => !p.includes("/drawing_"));
  if (!detail || !renders.length) return <Empty text="No renders yet: build the project first." />;
  const label = (p: string) => (p.split("/").pop() ?? p).replace(".png", "").replace(/_/g, " ");
  return (
    <div className="h-full overflow-auto p-2">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-2">
        {renders.map((p) => (
          <button key={p} type="button" onClick={() => setOpen(p)} className="overflow-hidden rounded border border-border bg-white text-left hover:ring-2 hover:ring-primary/50">
            <img src={fileUrl(detail.slug, p, version)} alt={label(p)} className="aspect-[4/3] w-full object-contain" loading="lazy" />
            <div className="border-t border-border bg-panel px-1.5 py-0.5 text-[11px]">{label(p)}</div>
          </button>
        ))}
      </div>
      {open && (
        <Dialog open onOpenChange={(o) => !o && setOpen(null)} title={label(open)} className="w-[min(1100px,96vw)]">
          <img src={fileUrl(detail.slug, open, version)} alt={label(open)} className="mx-auto max-h-[78vh] bg-white object-contain" />
        </Dialog>
      )}
    </div>
  );
}
