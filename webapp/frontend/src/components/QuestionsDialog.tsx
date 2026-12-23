// Claude's questions to the owner (D-061): one question set (questions/<file>.yaml) as a form.
// Measurements get a number field with the unit, Claude's estimate and its expected range;
// decisions get their options (the recommended one marked) and "Other"; everything else a
// text field. Saving writes the answers into the set and logs them in requirements.md; "Send
// and continue" also starts the headless /cad-apply run that uses them.
import { Bot, Check, ImageIcon, MessageSquarePlus, Ruler, Save, SquareCheck, Type } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, fileUrl } from "@/lib/api";
import type { Question, QuestionSet } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useStore } from "@/store";
import { ClaudeOptions, useClaudeChoice } from "./ClaudeOptions";
import { MeasurementCard } from "./panel/MeasurementsSection";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Input, Label, Textarea } from "./ui/input";
import { Tip } from "./ui/tooltip";

interface Draft {
  value: string; // measure: the number as typed; text: the text
  chosen: string[]; // choice: selected option labels
  other: string; // choice: free text ("Other")
  otherOn: boolean;
  remark: string;
  remarkOpen: boolean;
}

const EMPTY: Draft = { value: "", chosen: [], other: "", otherOn: false, remark: "", remarkOpen: false };

/** "27,4 mm" → 27.4; null when it is not a number. */
export function parseNumber(text: string, unit?: string | null): number | null {
  let t = text.trim().replace(",", ".");
  if (unit && t.toLowerCase().endsWith(unit.toLowerCase())) t = t.slice(0, -unit.length).trim();
  if (!t || !/^-?\d*\.?\d+$/.test(t)) return null;
  return Number(t);
}

function fromAnswer(q: Question): Draft {
  if (q.answer === null || q.answer === undefined) return { ...EMPTY, remark: q.comment ?? "", remarkOpen: Boolean(q.comment) };
  const base = { ...EMPTY, remark: q.comment ?? "", remarkOpen: Boolean(q.comment) };
  if (q.type === "measure") return { ...base, value: String(q.answer) };
  if (q.type === "choice") {
    const list = Array.isArray(q.answer) ? q.answer : [String(q.answer)];
    const labels = q.options.map((o) => o.label);
    const other = list.filter((v) => !labels.includes(v));
    return { ...base, chosen: list.filter((v) => labels.includes(v)), other: other.join("; "), otherOn: other.length > 0 };
  }
  return { ...base, value: String(q.answer) };
}

/** The answer to send, or null when the question has none yet. */
function answerOf(q: Question, d: Draft): number | string | string[] | null {
  if (q.type === "measure") return parseNumber(d.value, q.unit);
  if (q.type === "choice") {
    const picked = [...d.chosen, ...(d.otherOn && d.other.trim() ? [d.other.trim()] : [])];
    if (!picked.length) return null;
    return q.multiple ? picked : picked[0];
  }
  return d.value.trim() || null;
}

function problemOf(q: Question, d: Draft): string | null {
  if (q.type === "measure" && d.value.trim() && parseNumber(d.value, q.unit) === null) return "Not a number";
  if (q.type === "choice" && d.otherOn && !d.other.trim()) return "Describe your other answer";
  return null;
}

function rangeWarning(q: Question, d: Draft): string | null {
  if (q.type !== "measure") return null;
  const v = parseNumber(d.value, q.unit);
  if (v === null) return null;
  if ((q.min !== null && v < q.min) || (q.max !== null && v > q.max))
    return `Outside the expected ${q.min ?? "…"}–${q.max ?? "…"} ${q.unit ?? ""}: please check the value (it is sent as typed).`;
  return null;
}

const TYPE_ICON = { measure: Ruler, choice: SquareCheck, text: Type } as const;
const TYPE_LABEL = { measure: "measure", choice: "decide", text: "answer" } as const;

export function QuestionsDialog({
  set,
  open,
  onOpenChange,
}: {
  set: QuestionSet | null;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const { detail, claude, run, act, setLogOpen, reloadDetail, version } = useStore();
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const firstModel = Boolean(detail?.project && detail.summary.build === "never");
  const choice = useClaudeChoice(firstModel ? "new" : "change_large");

  // A new set (or the same set answered elsewhere): start from what the file holds.
  useEffect(() => {
    if (!set) return;
    setDrafts(Object.fromEntries(set.questions.map((q) => [q.id, fromAnswer(q)])));
    setComment(set.comment ?? "");
  }, [set?.file, set?.status]);

  const status = useMemo(() => {
    if (!set) return { answered: 0, missing: [] as string[], problems: [] as string[] };
    const missing: string[] = [];
    const problems: string[] = [];
    let answered = 0;
    set.questions.forEach((q) => {
      const d = drafts[q.id] ?? EMPTY;
      if (problemOf(q, d)) problems.push(q.id);
      if (answerOf(q, d) !== null || d.remark.trim()) answered += 1;
      else missing.push(q.id);
    });
    return { answered, missing, problems };
  }, [set, drafts]);

  if (!detail || !set) return null;
  const mine = run && run.slug === detail.slug ? run : null;
  const running = Boolean(mine && (mine.status === "running" || mine.status === "cancelling"));
  const otherBusy = Boolean(claude?.active && claude.active.slug !== detail.slug);
  const complete = status.missing.length === 0 && status.problems.length === 0;
  const readOnly = set.status === "done" || running;
  const canRun = complete && !readOnly && !busy && Boolean(claude?.available) && !otherBusy;
  const runBlocked = !complete
    ? "Answer every question first (or add a remark where you cannot)"
    : running
      ? "Claude is working on this project"
      : !claude?.available
        ? "Claude Code CLI not found: save the answers and continue from VS Code"
        : otherBusy
          ? `Claude is working on ${claude?.active?.slug} (one run at a time)`
          : "";

  const update = (id: string, patch: Partial<Draft>) => setDrafts((all) => ({ ...all, [id]: { ...(all[id] ?? EMPTY), ...patch } }));

  const send = async (withRun: boolean) => {
    setBusy(true);
    const answers: Record<string, number | string | string[] | null> = {};
    const comments: Record<string, string> = {};
    set.questions.forEach((q) => {
      const d = drafts[q.id] ?? EMPTY;
      answers[q.id] = answerOf(q, d);
      if (d.remark.trim()) comments[q.id] = d.remark.trim();
    });
    const out = await act(
      () =>
        api.answerQuestions(detail.slug, set.file, {
          answers,
          comments,
          comment,
          run: withRun ? { model: choice.value?.model, effort: choice.value?.effort } : null,
        }),
      withRun ? undefined : "Answers saved",
    );
    await reloadDetail();
    setBusy(false);
    if (out) {
      if (out.run) setLogOpen(true);
      onOpenChange(false);
    }
  };

  // The photo measurements this set refers to: the card, or the name if the file is gone.
  const measured = (set.measurements ?? []).map(
    (name) => (detail.measurements ?? []).find((m) => m.name === name) ?? name,
  );

  const answeredNote =
    set.status === "answered"
      ? "You answered these already; you can still change the answers until Claude has used them."
      : set.status === "done"
        ? `Claude used these answers in iteration ${set.iteration ?? "?"}: ${set.result}`
        : null;

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={`Claude asks: ${set.summary}`}
      description={`${set.questions.length} question${set.questions.length === 1 ? "" : "s"} · ${detail.project?.name ?? detail.slug} · questions/${set.file}`}
      className="w-[min(760px,96vw)]"
    >
      <form
        className="flex flex-col gap-3"
        data-testid="questions-dialog"
        onSubmit={(e) => {
          e.preventDefault();
          if (canRun) send(true);
        }}
      >
        {set.intro && <p className="rounded-md border border-border bg-panel p-2 text-[13px] leading-snug whitespace-pre-line">{set.intro}</p>}
        {measured.length > 0 && (
          <div className="flex flex-col gap-1.5" data-testid="questions-measurements">
            <p className="text-[13px] font-medium">
              Measured in your photos: check the marked points before you answer
            </p>
            {measured.map((m) =>
              typeof m === "string" ? (
                <p key={m} className="text-xs text-warn">
                  measurement {m} not found in measurements/
                </p>
              ) : (
                <MeasurementCard key={m.name} m={m} slug={detail.slug} version={version} />
              ),
            )}
          </div>
        )}
        {answeredNote && <p className="text-[11px] text-muted-foreground">{answeredNote}</p>}
        <fieldset disabled={readOnly || busy} className="flex flex-col gap-3">
          {set.questions.map((q, i) => (
            <QuestionCard key={q.id} n={i + 1} q={q} d={drafts[q.id] ?? EMPTY} slug={detail.slug} version={version} onChange={(patch) => update(q.id, patch)} />
          ))}
          <div className="flex flex-col gap-1">
            <Label htmlFor="questions-comment">Anything else Claude should know? (optional)</Label>
            <Textarea id="questions-comment" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} className="text-[13px]" />
          </div>
        </fieldset>
        {!readOnly && <ClaudeOptions choice={choice} disabled={!claude?.available} />}
        <div className="flex flex-wrap items-center justify-end gap-2">
          <span className="mr-auto text-[11px] text-muted-foreground" data-testid="questions-progress">
            {status.answered} of {set.questions.length} answered
          </span>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {readOnly ? "Close" : "Later"}
          </Button>
          {!readOnly && (
            <>
              <Tip content={complete ? "Save the answers; continue later here or from VS Code" : runBlocked}>
                <span>
                  <Button variant="outline" onClick={() => send(false)} disabled={!complete || busy}>
                    <Save /> Save answers
                  </Button>
                </span>
              </Tip>
              <Tip content={runBlocked || `Saves the answers, then runs “${detail.claude_command}” headless`}>
                <span>
                  <Button type="submit" disabled={!canRun}>
                    <Bot /> {busy ? "Sending…" : "Send answers and continue"}
                  </Button>
                </span>
              </Tip>
            </>
          )}
        </div>
      </form>
    </Dialog>
  );
}

function QuestionCard({
  n,
  q,
  d,
  slug,
  version,
  onChange,
}: {
  n: number;
  q: Question;
  d: Draft;
  slug: string;
  version: number;
  onChange: (patch: Partial<Draft>) => void;
}) {
  const Icon = TYPE_ICON[q.type];
  const warning = rangeWarning(q, d);
  const problem = problemOf(q, d);
  const done = answerOf(q, d) !== null || Boolean(d.remark.trim());
  const inputId = `q-${q.id}`;
  return (
    <section className={cn("flex flex-col gap-1.5 rounded-md border p-2.5", done ? "border-ok/40" : "border-border")} data-testid={`question-${q.id}`}>
      <div className="flex items-start gap-2">
        <span className={cn("mt-px flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold", done ? "bg-ok/20 text-ok" : "bg-muted")}>
          {done ? <Check className="size-3" /> : n}
        </span>
        <label htmlFor={q.type === "choice" ? undefined : inputId} className="flex-1 text-[13px] font-medium leading-snug">
          {q.text}
        </label>
        <span className="flex shrink-0 items-center gap-1 rounded bg-muted px-1.5 py-px text-[10px] text-muted-foreground">
          <Icon className="size-3" /> {TYPE_LABEL[q.type]}
        </span>
      </div>
      {q.detail && <p className="pl-7 text-xs leading-snug whitespace-pre-line text-muted-foreground">{q.detail}</p>}
      {q.image && (
        <a href={fileUrl(slug, q.image, version)} target="_blank" rel="noreferrer" className="ml-7 self-start" title="Open the image full size">
          <img src={fileUrl(slug, q.image, version)} alt={`Image for: ${q.text}`} className="max-h-80 max-w-full rounded border border-border object-contain" />
          <span className="flex items-center gap-1 text-[10px] text-muted-foreground"><ImageIcon className="size-3" /> click to open full size</span>
        </a>
      )}
      <div className="pl-7">
        {q.type === "measure" && (
          <div className="flex flex-wrap items-center gap-2">
            <Input
              id={inputId}
              inputMode="decimal"
              className="h-8 w-32 text-[13px] tabular-nums"
              value={d.value}
              placeholder={q.estimate !== null ? `≈ ${q.estimate}` : ""}
              onChange={(e) => onChange({ value: e.target.value })}
              aria-invalid={Boolean(problem)}
            />
            <span className="text-xs">{q.unit}</span>
            {q.estimate !== null && (
              <>
                <span className="text-[11px] text-muted-foreground">
                  Claude's estimate: {q.estimate} {q.unit}
                  {q.min !== null || q.max !== null ? ` · expected ${q.min ?? "…"}–${q.max ?? "…"} ${q.unit}` : ""}
                </span>
                <Button size="sm" variant="ghost" onClick={() => onChange({ value: String(q.estimate) })}>
                  Use estimate
                </Button>
              </>
            )}
          </div>
        )}
        {q.type === "choice" && (
          <div className="flex flex-col gap-1" role={q.multiple ? "group" : "radiogroup"} aria-label={q.text}>
            {q.options.map((o) => {
              const on = d.chosen.includes(o.label);
              return (
                <label key={o.label} className={cn("flex cursor-pointer items-start gap-2 rounded border px-2 py-1.5", on ? "border-primary/60 bg-accent" : "border-border hover:bg-muted")}>
                  <input
                    type={q.multiple ? "checkbox" : "radio"}
                    name={inputId}
                    className="mt-0.5"
                    checked={on}
                    onChange={() =>
                      onChange(
                        q.multiple
                          ? { chosen: on ? d.chosen.filter((c) => c !== o.label) : [...d.chosen, o.label] }
                          : { chosen: [o.label], otherOn: false },
                      )
                    }
                  />
                  <span className="flex-1 text-xs">
                    <span className="font-medium">{o.label}</span>
                    {q.recommended === o.label && <span className="ml-1.5 rounded bg-ok/15 px-1 py-px text-[10px] text-ok">recommended</span>}
                    {o.detail && <span className="block text-[11px] leading-snug text-muted-foreground">{o.detail}</span>}
                  </span>
                </label>
              );
            })}
            {q.other && (
              <label className={cn("flex items-start gap-2 rounded border px-2 py-1.5", d.otherOn ? "border-primary/60 bg-accent" : "border-border")}>
                <input
                  type={q.multiple ? "checkbox" : "radio"}
                  name={inputId}
                  className="mt-1.5"
                  checked={d.otherOn}
                  onChange={() => onChange(q.multiple ? { otherOn: !d.otherOn } : { otherOn: true, chosen: [] })}
                />
                <span className="flex flex-1 flex-col gap-1 text-xs">
                  <span className="font-medium">Other</span>
                  <Input
                    value={d.other}
                    placeholder="Your own answer"
                    onFocus={() => !d.otherOn && onChange(q.multiple ? { otherOn: true } : { otherOn: true, chosen: [] })}
                    onChange={(e) => onChange({ other: e.target.value })}
                  />
                </span>
              </label>
            )}
          </div>
        )}
        {q.type === "text" && <Textarea id={inputId} rows={3} className="w-full text-[13px]" value={d.value} onChange={(e) => onChange({ value: e.target.value })} />}
        {problem && <p className="mt-1 text-[11px] text-bad">{problem}</p>}
        {warning && <p className="mt-1 text-[11px] text-warn">{warning}</p>}
        {d.remarkOpen ? (
          <Input
            className="mt-1.5 w-full"
            value={d.remark}
            placeholder={q.type === "measure" ? "Remark, e.g. “cannot measure: it is glued in”" : "Remark (optional)"}
            onChange={(e) => onChange({ remark: e.target.value })}
            aria-label={`Remark on: ${q.text}`}
          />
        ) : (
          <button type="button" className="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground hover:underline" onClick={() => onChange({ remarkOpen: true })}>
            <MessageSquarePlus className="size-3" /> add a remark{q.type === "measure" ? " (or say why you cannot measure it)" : ""}
          </button>
        )}
      </div>
    </section>
  );
}

/** Open sets first, then answered ones Claude has not used yet. */
export function openSets(sets: QuestionSet[] | undefined): QuestionSet[] {
  return (sets ?? []).filter((s) => s.status === "open");
}

export function answeredSets(sets: QuestionSet[] | undefined): QuestionSet[] {
  return (sets ?? []).filter((s) => s.status === "answered");
}
