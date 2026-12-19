// Inputs (spec §13.3): thumbnails with lightbox, drag-and-drop upload, reference files with
// "show in viewer" toggles, notes.
import { ChevronLeft, ChevronRight, Eye, EyeOff, FileBox, FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { api, fileUrl, thumbUrl } from "@/lib/api";
import { fmtBytes } from "@/lib/utils";
import { useStore } from "@/store";
import { useViewerPrefs } from "@/viewerPrefs";
import { DropZone } from "../DropZone";
import { Dialog } from "../ui/dialog";
import { Section } from "../ui/section";
import { Tip } from "../ui/tooltip";

export function InputsSection() {
  const { detail, act, version, reloadDetail } = useStore();
  const { hiddenRefs, toggleRef } = useViewerPrefs();
  const [lightbox, setLightbox] = useState<number | null>(null);
  const [notes, setNotes] = useState<string | null>(null);
  if (!detail) return null;
  const { images, refs } = detail.inputs;
  const slug = detail.slug;

  const upload = async (files: File[]) => {
    const out = await act(() => api.upload(slug, files));
    if (out) {
      await reloadDetail();
    }
  };

  return (
    <Section title={`Inputs${images.length + refs.length ? ` (${images.length + refs.length})` : ""}`}>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(64px,1fr))] gap-1.5">
        {images.map((img, i) => (
          <button
            key={img.name}
            type="button"
            className="aspect-square overflow-hidden rounded border border-border bg-muted hover:ring-2 hover:ring-primary/50"
            onClick={() => setLightbox(i)}
            title={img.name}
          >
            <img src={thumbUrl(slug, img.name, version)} alt={img.name} className="size-full object-cover" loading="lazy" />
          </button>
        ))}
        <DropZone onFiles={upload} className="aspect-square p-1" >
          <span className="text-lg leading-none">+</span>
          <span>upload</span>
        </DropZone>
      </div>
      {refs.length > 0 && (
        <ul className="mt-2 flex flex-col gap-0.5">
          {refs.map((r) => {
            const hidden = hiddenRefs.includes(r.name);
            return (
              <li key={r.name} className="flex items-center gap-1.5 text-xs">
                <FileBox className="size-3.5 text-muted-foreground" />
                <Tip content={r.note ?? ""}>
                  <a className="flex-1 truncate hover:underline" href={fileUrl(slug, r.path)} download>
                    {r.name}
                  </a>
                </Tip>
                <span className="text-[10px] text-muted-foreground">{fmtBytes(r.size)}</span>
                <Tip content={hidden ? "Show in viewer" : "Hide in viewer"}>
                  <button type="button" className="rounded p-0.5 hover:bg-muted" onClick={() => toggleRef(r.name)} aria-label={`${hidden ? "Show" : "Hide"} ${r.name} in viewer`}>
                    {hidden ? <EyeOff className="size-3.5 text-muted-foreground" /> : <Eye className="size-3.5" />}
                  </button>
                </Tip>
              </li>
            );
          })}
        </ul>
      )}
      {detail.inputs.notes && (
        <NotesLink slug={slug} path={detail.inputs.notes} notes={notes} setNotes={setNotes} />
      )}
      <Lightbox
        slug={slug}
        images={images.map((i) => i.path)}
        index={lightbox}
        onIndex={setLightbox}
        version={version}
      />
    </Section>
  );
}

function NotesLink({ slug, path, notes, setNotes }: { slug: string; path: string; notes: string | null; setNotes: (s: string | null) => void }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (open) api.text(slug, path).then(setNotes);
  }, [open, slug, path, setNotes]);
  return (
    <>
      <button type="button" className="mt-1.5 flex items-center gap-1.5 text-xs hover:underline" onClick={() => setOpen(true)}>
        <FileText className="size-3.5 text-muted-foreground" /> input/notes.md
      </button>
      <Dialog open={open} onOpenChange={setOpen} title="input/notes.md">
        <pre className="max-h-[60vh] overflow-auto text-xs whitespace-pre-wrap">{notes ?? "…"}</pre>
      </Dialog>
    </>
  );
}

function Lightbox({ slug, images, index, onIndex, version }: { slug: string; images: string[]; index: number | null; onIndex: (i: number | null) => void; version: number }) {
  useEffect(() => {
    if (index === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") onIndex((index + 1) % images.length);
      if (e.key === "ArrowLeft") onIndex((index - 1 + images.length) % images.length);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, images.length, onIndex]);
  if (index === null || !images[index]) return null;
  const path = images[index];
  return (
    <Dialog open onOpenChange={(o) => !o && onIndex(null)} title={path.split("/").pop() ?? path} className="w-[min(1100px,96vw)]">
      <div className="relative flex items-center justify-center bg-muted">
        <img src={fileUrl(slug, path, version)} alt={path} className="max-h-[75vh] max-w-full object-contain" />
        {images.length > 1 && (
          <>
            <button type="button" className="absolute left-1 rounded-full bg-background/80 p-1" onClick={() => onIndex((index - 1 + images.length) % images.length)} aria-label="Previous">
              <ChevronLeft className="size-5" />
            </button>
            <button type="button" className="absolute right-1 rounded-full bg-background/80 p-1" onClick={() => onIndex((index + 1) % images.length)} aria-label="Next">
              <ChevronRight className="size-5" />
            </button>
          </>
        )}
      </div>
    </Dialog>
  );
}
