// "New project" (spec §13.3): created by the backend via cadlib (no Claude), same scaffold
// as `cad new`, plus a pending "Create the first model" request. Optionally starts the
// "Generate with Claude" run right away.
import { Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { RequirementKind } from "@/lib/types";
import { fmtBytes } from "@/lib/utils";
import { useStore } from "@/store";
import { ClaudeOptions, useClaudeChoice } from "./ClaudeOptions";
import { DropZone } from "./DropZone";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Input, Label, Select, Textarea } from "./ui/input";

const slugify = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64);

export function NewProjectDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const { config, claude, act, select, reloadProjects } = useStore();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [purpose, setPurpose] = useState("");
  const [material, setMaterial] = useState("");
  const [printer, setPrinter] = useState("auto");
  const [reqs, setReqs] = useState<{ text: string; kind: RequirementKind }[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [generate, setGenerate] = useState(true);
  const [busy, setBusy] = useState(false);
  const choice = useClaudeChoice("new");

  const reset = () => {
    setName("");
    setSlug("");
    setPurpose("");
    setMaterial("");
    setPrinter("auto");
    setReqs([]);
    setFiles([]);
    choice.reset();
  };

  const submit = async () => {
    setBusy(true);
    const form = new FormData();
    form.append("name", name.trim());
    if (slug.trim()) form.append("slug", slug.trim());
    form.append("purpose", purpose);
    if (material) form.append("material", material);
    form.append("printer", printer);
    form.append(
      "requirements",
      JSON.stringify(reqs.filter((r) => r.text.trim()).map((r) => ({ text: r.text.trim(), kind: r.kind }))),
    );
    for (const f of files) form.append("files", f, f.name);
    const out = await act(() => api.createProject(form), "Project created");
    if (out) {
      await reloadProjects();
      select(out.slug);
      if (generate && claude?.available) {
        await act(
          () => api.startRun(out.slug, { model: choice.value?.model, effort: choice.value?.effort }),
          "Claude is generating the first model",
        );
      }
      reset();
      onOpenChange(false);
    }
    setBusy(false);
  };

  const effectiveSlug = slug.trim() || slugify(name);

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New project"
      description="Creates projects/<slug>/ like `cad new`. Claude can generate the first model afterwards."
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) submit();
        }}
      >
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor="np-name">Name</Label>
            <Input id="np-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Cable clip" autoFocus required />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="np-slug">Slug</Label>
            <Input id="np-slug" value={slug} onChange={(e) => setSlug(e.target.value)} placeholder={effectiveSlug || "cable-clip"} />
          </div>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="np-purpose">Purpose — what is it for, where does it go, what must it hold?</Label>
          <Textarea id="np-purpose" rows={6} className="resize-y text-[13px] leading-snug" value={purpose} onChange={(e) => setPurpose(e.target.value)} />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1">
            <Label htmlFor="np-material">Material</Label>
            <Select id="np-material" value={material} onChange={(e) => setMaterial(e.target.value)}>
              <option value="">default ({config?.material_default ?? "PLA"})</option>
              {config?.materials.map((m) => (
                <option key={m.id} value={m.id}>{m.id}</option>
              ))}
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="np-printer">Printer</Label>
            <Select id="np-printer" value={printer} onChange={(e) => setPrinter(e.target.value)}>
              <option value="auto">auto (smallest that fits)</option>
              {config?.printers.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </Select>
          </div>
        </div>
        <div className="flex flex-col gap-1">
          <div className="flex items-center justify-between">
            <Label>Initial requirements</Label>
            <Button size="sm" variant="ghost" onClick={() => setReqs([...reqs, { text: "", kind: "dimension" }])}>
              <Plus /> Add
            </Button>
          </div>
          {reqs.map((r, i) => (
            <div key={i} className="flex gap-1">
              <Select
                value={r.kind}
                onChange={(e) => setReqs(reqs.map((x, j) => (j === i ? { ...x, kind: e.target.value as RequirementKind } : x)))}
                aria-label="Kind"
              >
                {(config?.requirement_kinds ?? ["note"]).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </Select>
              <Input
                className="flex-1"
                value={r.text}
                placeholder="e.g. holds a 6 mm cable"
                onChange={(e) => setReqs(reqs.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
                aria-label="Requirement text"
              />
              <Button size="icon" variant="ghost" onClick={() => setReqs(reqs.filter((_, j) => j !== i))} aria-label="Remove">
                <Trash2 />
              </Button>
            </div>
          ))}
        </div>
        <div className="flex flex-col gap-1">
          <Label>Photos and reference files</Label>
          <DropZone onFiles={(f) => setFiles([...files, ...f])} />
          {files.map((f, i) => (
            <div key={i} className="flex items-center gap-2 text-xs">
              <span className="flex-1 truncate">{f.name}</span>
              <span className="text-muted-foreground">{fmtBytes(f.size)}</span>
              <button type="button" onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`}>
                <X className="size-3" />
              </button>
            </div>
          ))}
        </div>
        <label className="flex items-center gap-1.5 text-xs">
          <input type="checkbox" checked={generate} disabled={!claude?.available} onChange={(e) => setGenerate(e.target.checked)} />
          Generate the first model with Claude right away
          {!claude?.available && <span className="text-muted-foreground">(Claude CLI not available)</span>}
        </label>
        {generate && claude?.available && <ClaudeOptions choice={choice} />}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" disabled={!name.trim() || busy}>
            {busy ? "Creating…" : `Create ${effectiveSlug || "project"}`}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
