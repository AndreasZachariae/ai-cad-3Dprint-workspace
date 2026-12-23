// The banner for Claude's questions (D-061), at the top of the project panel: an open set
// ("Claude needs N answers") opens the question form, once by itself when it appears (after
// the run that asked has ended), then from the banner; answered sets that Claude has not used
// yet say so and can be edited until the next run.
import { MessageCircleQuestion, PencilLine } from "lucide-react";
import { useEffect, useState } from "react";
import type { QuestionSet } from "@/lib/types";
import { useStore } from "@/store";
import { answeredSets, openSets, QuestionsDialog } from "../QuestionsDialog";
import { Button } from "../ui/button";

const SEEN_KEY = "cad-questions-shown";

function seen(): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(SEEN_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

function markSeen(key: string) {
  const all = seen();
  all.add(key);
  sessionStorage.setItem(SEEN_KEY, JSON.stringify([...all]));
}

export function QuestionsBanner() {
  const { detail, run } = useStore();
  const [shown, setShown] = useState<string | null>(null);
  const sets = detail?.questions;
  const waiting = openSets(sets);
  const answered = answeredSets(sets);
  const slug = detail?.slug ?? "";
  const running = Boolean(run && run.slug === slug && (run.status === "running" || run.status === "cancelling"));

  // Open a new question set by itself, once per browser session, when no run is going on.
  const first = waiting[0];
  useEffect(() => {
    if (!first || running) return;
    const key = `${slug}/${first.file}`;
    if (seen().has(key)) return;
    markSeen(key);
    setShown(first.file);
  }, [slug, first?.file, running]);

  if (!detail || (!waiting.length && !answered.length)) return null;
  const current: QuestionSet | null = (sets ?? []).find((s) => s.file === shown) ?? null;

  return (
    <>
      {waiting.map((s) => (
        <div key={s.file} className="flex items-center gap-2 border-b border-border bg-proposed/10 px-3 py-1.5 text-xs" data-testid="questions-banner">
          <MessageCircleQuestion className="size-4 shrink-0 text-proposed" />
          <span className="flex-1">
            <b>Claude needs {s.questions.length === 1 ? "an answer" : `${s.questions.length} answers`}</b> before it continues: {s.summary}
          </span>
          <Button size="sm" onClick={() => setShown(s.file)} disabled={running}>
            Answer…
          </Button>
        </div>
      ))}
      {answered.map((s) => (
        <div key={s.file} className="flex items-center gap-2 border-b border-border bg-ok/10 px-3 py-1 text-[11px]">
          <PencilLine className="size-3.5 shrink-0 text-ok" />
          <span className="flex-1">
            Your answers to “{s.summary}” wait for the next Claude run{running ? " (running now)" : ""}.
          </span>
          <Button size="sm" variant="outline" onClick={() => setShown(s.file)} disabled={running}>
            Edit / continue…
          </Button>
        </div>
      ))}
      <QuestionsDialog set={current} open={current !== null} onOpenChange={(o) => !o && setShown(null)} />
    </>
  );
}
