// The change dialog (D-054): describe a change in as many words as needed, add photos or
// reference files, see which model and effort Claude will use, then save it as a pending
// request or apply it (with every other pending request) in a headless /cad-apply run.
// The text and the files become one request file (requests/), so the run, the VS Code chat
// and the next session all see them.
import { Bot, Save, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { RunKind } from "@/lib/types";
import { fmtBytes } from "@/lib/utils";
import { useStore } from "@/store";
import { ClaudeOptions, runKind, useClaudeChoice } from "./ClaudeOptions";
import { DropZone } from "./DropZone";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Label, Textarea } from "./ui/input";
import { Tip } from "./ui/tooltip";

export function ChangeDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { detail, claude, run, act, setLogOpen, reloadDetail } = useStore();
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const pending = detail?.requests.filter((r) => r.status === "pending") ?? [];
  const answered = detail?.questions?.filter((q) => q.status === "answered") ?? [];
  const firstModel = Boolean(detail?.project && detail.summary.build === "never");
  const kind: RunKind = runKind({ firstModel, files: files.length, textLength: text.length, pending: pending.length });
  const choice = useClaudeChoice(kind);
  const previews = useMemo(() => files.map((f) => (f.type.startsWith("image/") ? URL.createObjectURL(f) : null)), [files]);
  useEffect(() => () => previews.forEach((u) => u && URL.revokeObjectURL(u)), [previews]);
  if (!detail) return null;

  const mine = run && run.slug === detail.slug ? run : null;
  const running = Boolean(mine && (mine.status === "running" || mine.status === "cancelling"));
  const otherBusy = Boolean(claude?.active && claude.active.slug !== detail.slug);
  const hasText = text.trim() !== "";
  const work = pending.length + answered.length;
  const canRun = Boolean(claude?.available) && !running && !otherBusy && (hasText || work > 0) && !busy;
  const runBlocked = !claude?.available
    ? "Claude Code CLI not found in the container: save the request and apply it from VS Code"
    : otherBusy
      ? `Claude is working on ${claude?.active?.slug} (one run at a time)`
      : running
        ? "A run for this project is in progress"
        : !hasText && work === 0
          ? "Describe the change first"
          : "";

  // Escape and Cancel keep the draft (text, files, model) for the next opening.
  const close = () => onOpenChange(false);
  const done = () => {
    setText("");
    setFiles([]);
    choice.reset();
    onOpenChange(false);
  };
  const save = async (): Promise<boolean> => {
    if (!hasText) return true; // nothing new: apply the pending requests only
    const out = await act(() => api.addRequestWithFiles(detail.slug, text.trim(), files));
    return Boolean(out);
  };
  const saveOnly = async () => {
    setBusy(true);
    if (await save()) {
      await reloadDetail();
      done();
    }
    setBusy(false);
  };
  const apply = async () => {
    setBusy(true);
    if (await save()) {
      const r = await act(() => api.startRun(detail.slug, { model: choice.value?.model, effort: choice.value?.effort }));
      await reloadDetail();
      if (r) {
        setLogOpen(true);
        done();
      }
    }
    setBusy(false);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => (o ? onOpenChange(true) : close())}
      title={firstModel ? `Generate the first model of ${detail.project?.name ?? detail.slug}` : `Change ${detail.project?.name ?? detail.slug}`}
      description="Claude applies this with /cad-apply, together with every pending request, and runs the build loop."
      className="w-[min(680px,94vw)]"
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (canRun) apply();
        }}
      >
        {answered.length > 0 && (
          <p className="text-[11px] text-ok">
            Claude also uses your answers to: {answered.map((q) => `“${q.summary}”`).join(", ")}.
          </p>
        )}
        {pending.length > 0 && (
          <div className="flex flex-col gap-0.5">
            <Label>Pending requests ({pending.length}) — Claude handles these too</Label>
            <ul className="max-h-28 overflow-auto rounded-md border border-border p-1.5">
              {pending.map((r) => (
                <li key={r.file} className="truncate text-[11px]" title={r.body ?? r.summary}>
                  <span className="mr-1 text-warn">●</span>
                  {r.summary}
                  <span className="ml-1 text-muted-foreground">({r.source})</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="flex flex-col gap-1">
          <Label htmlFor="change-text">{firstModel ? "Anything to add before Claude starts? (optional)" : "What should change?"}</Label>
          <Textarea
            id="change-text"
            rows={9}
            className="resize-y text-[13px] leading-snug"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && canRun) {
                e.preventDefault();
                apply();
              }
            }}
            placeholder={
              "Describe the change in your own words, as long as you like. For example:\n" +
              "The cable is 7 mm, not 6 mm: widen the channel. The screw head sticks out on the photo, sink it deeper."
            }
            autoFocus
          />
          <span className="text-[10px] text-muted-foreground">
            The first line becomes the request's summary. Ctrl+Enter applies.
          </span>
        </div>
        <div className="flex flex-col gap-1">
          <Label>Photos and reference files for this change</Label>
          <DropZone onFiles={(f) => setFiles([...files, ...f])} className="py-3" />
          {files.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {files.map((f, i) => (
                <li key={`${f.name}-${i}`} className="flex items-center gap-1.5 rounded border border-border p-1 text-[11px]">
                  {previews[i] ? (
                    <img src={previews[i]!} alt={f.name} className="size-10 rounded object-cover" />
                  ) : null}
                  <span className="max-w-40 truncate" title={f.name}>{f.name}</span>
                  <span className="text-muted-foreground">{fmtBytes(f.size)}</span>
                  <button type="button" className="rounded p-0.5 hover:bg-muted" onClick={() => setFiles(files.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`}>
                    <X className="size-3" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {files.length > 0 && !hasText && (
            <span className="text-[11px] text-warn">Say in a few words what the files show, so Claude knows what to do with them.</span>
          )}
        </div>
        <ClaudeOptions choice={choice} disabled={!claude?.available} />
        <div className="flex items-center justify-end gap-2">
          <Button variant="outline" onClick={close}>Cancel</Button>
          <Tip content="Save it as a pending request without starting Claude (apply later, here or from VS Code)">
            <span>
              <Button variant="outline" onClick={saveOnly} disabled={!hasText || busy}>
                <Save /> Save as request
              </Button>
            </span>
          </Tip>
          <Tip content={runBlocked || `Runs “${detail.claude_command}” headless (max ${claude?.max_turns} turns)`}>
            <span>
              <Button type="submit" disabled={!canRun}>
                <Bot /> {busy ? "Starting…" : firstModel ? "Generate with Claude" : "Apply with Claude"}
              </Button>
            </span>
          </Tip>
        </div>
      </form>
    </Dialog>
  );
}
