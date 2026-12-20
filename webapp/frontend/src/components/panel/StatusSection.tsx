// Status (spec §13.2/§13.3): check summary, iteration, pending requests, the Claude run
// button (+ cancel, live log in the viewer pane), the VS Code fallback and downloads.
import { Bot, ChevronDown, ChevronRight, CircleAlert, CircleCheck, CircleX, Copy, Download, FileDown, MessageSquarePlus, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { api, fileUrl } from "@/lib/api";
import type { ReportCheck } from "@/lib/types";
import { buildErrorText, cn, copyText, fmtNum, fmtTime } from "@/lib/utils";
import { useStore } from "@/store";
import { CheckCounts } from "../status";
import { Button } from "../ui/button";
import { Input, Textarea } from "../ui/input";
import { Section } from "../ui/section";
import { Tip } from "../ui/tooltip";

function useIteration(slug: string, version: number): string | null {
  const [iter, setIter] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    api.text(slug, "changelog.md").then((t) => {
      const m = t?.match(/^## iter (\d+)/m);
      if (alive) setIter(m ? m[1] : null);
    });
    return () => {
      alive = false;
    };
  }, [slug, version]);
  return iter;
}

export function StatusSection() {
  const { detail, version } = useStore();
  const slug = detail?.slug ?? "";
  const iter = useIteration(slug, version);
  const [showChecks, setShowChecks] = useState(false);
  if (!detail) return null;
  const report = detail.report;
  const summary = detail.summary;
  const notPassed = (report?.checks ?? []).filter((c) => c.status === "fail");
  const mass = report?.assembly?.mass_g ?? report?.parts.reduce((s, p) => s + (p.mass_g ?? 0), 0);

  return (
    <Section title="Status">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        <button type="button" className="flex items-center gap-1 hover:underline" onClick={() => setShowChecks(!showChecks)} aria-expanded={showChecks}>
          {showChecks ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
          checks <CheckCounts checks={summary.checks} />
        </button>
        {iter && <span className="text-muted-foreground">iter {iter}</span>}
        {mass ? <span className="text-muted-foreground">{fmtNum(mass)} g {report?.material?.id}</span> : null}
        {report && (
          <Tip content={`report.json: ${report.generated_at}`}>
            <span className={cn("text-muted-foreground", summary.build === "failed" && "text-bad")}>
              {summary.build === "failed" ? "build failed" : `built ${fmtTime(report.generated_at)}`}
            </span>
          </Tip>
        )}
        {summary.build === "never" && <span className="text-muted-foreground">not built yet</span>}
      </div>
      {report?.build.error && (
        <pre className="mt-1 max-h-40 overflow-auto rounded bg-bad/10 p-1.5 text-[11px] whitespace-pre-wrap text-bad select-text" data-testid="build-error">{buildErrorText(report.build.error)}</pre>
      )}
      {!showChecks && notPassed.length > 0 && (
        <ul className="mt-1 flex flex-col gap-0.5">
          {notPassed.map((c) => <CheckLine key={c.id} c={c} />)}
        </ul>
      )}
      {showChecks && (
        <ul className="mt-1 flex max-h-60 flex-col gap-0.5 overflow-auto">
          {(report?.checks ?? []).map((c) => <CheckLine key={c.id} c={c} />)}
        </ul>
      )}
      <ClaudeBox />
      <Downloads />
    </Section>
  );
}

function CheckLine({ c }: { c: ReportCheck }) {
  const icon =
    c.status === "pass" ? <CircleCheck className="size-3 shrink-0 text-ok" /> :
    c.status === "skip" ? <CircleAlert className="size-3 shrink-0 text-muted-foreground" /> :
    c.severity === "error" ? <CircleX className="size-3 shrink-0 text-bad" /> :
    c.severity === "warning" ? <CircleAlert className="size-3 shrink-0 text-warn" /> :
    <CircleAlert className="size-3 shrink-0 text-info" />;
  return (
    <li className="flex items-start gap-1 text-[11px]">
      <span className="pt-0.5">{icon}</span>
      <span className="text-muted-foreground">{c.part ? `${c.part}: ` : ""}{c.name}</span>
      <span className="flex-1 truncate" title={c.message}>— {c.message}</span>
    </li>
  );
}

function ClaudeBox() {
  const { detail, claude, run, act, setLogOpen, reloadDetail, notify } = useStore();
  const [instruction, setInstruction] = useState("");
  const [showInstr, setShowInstr] = useState(false);
  const [reqText, setReqText] = useState("");
  const [addingReq, setAddingReq] = useState(false);
  if (!detail) return null;
  const pending = detail.requests.filter((r) => r.status === "pending");
  const mine = run && run.slug === detail.slug ? run : null;
  const running = mine && (mine.status === "running" || mine.status === "cancelling");
  const otherBusy = claude?.active && claude.active.slug !== detail.slug;
  const canStart = Boolean(claude?.available) && !running && !otherBusy && (pending.length > 0 || instruction.trim() !== "");
  const placeholder = detail.project && detail.summary.build === "never";

  const start = async () => {
    const r = await act(() => api.startRun(detail.slug, instruction.trim()));
    if (r) {
      setInstruction("");
      setShowInstr(false);
      setLogOpen(true);
    }
  };
  const cancel = async () => {
    if (mine) await act(() => api.cancelRun(detail.slug, mine.id), "Cancelling the Claude run");
  };
  const addRequest = async () => {
    const [summary, ...rest] = reqText.trim().split("\n");
    const ok = await act(() => api.addRequest(detail.slug, summary.slice(0, 200), [summary, ...rest].join("\n")), "Change request added");
    if (ok) {
      setReqText("");
      setAddingReq(false);
      reloadDetail();
    }
  };
  const copy = async () => {
    await copyText(detail.claude_command);
    notify(`Copied “${detail.claude_command}” — paste it into the Claude chat in VS Code`);
  };

  return (
    <div className="mt-2 flex flex-col gap-1.5 border-t border-border pt-2">
      <div className="flex items-center justify-between text-[11px] text-muted-foreground">
        <span>{pending.length} pending request{pending.length === 1 ? "" : "s"}</span>
        <button type="button" className="flex items-center gap-1 hover:text-foreground" onClick={() => setAddingReq(!addingReq)}>
          <MessageSquarePlus className="size-3" /> request
        </button>
      </div>
      {pending.length > 0 && (
        <ul className="flex flex-col gap-0.5">
          {pending.map((r) => (
            <li key={r.file} className="truncate text-[11px]" title={r.body ?? r.summary}>
              <span className="mr-1 text-warn">●</span>{r.summary}
              <span className="ml-1 text-muted-foreground">({r.source})</span>
            </li>
          ))}
        </ul>
      )}
      {addingReq && (
        <div className="flex flex-col gap-1">
          <Textarea rows={3} value={reqText} onChange={(e) => setReqText(e.target.value)} placeholder={"Change request for Claude: first line is the summary"} autoFocus />
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="outline" onClick={() => setAddingReq(false)}>Cancel</Button>
            <Button size="sm" onClick={addRequest} disabled={!reqText.trim()}>Add request</Button>
          </div>
        </div>
      )}
      {showInstr && (
        <Input value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="Extra instruction for this run (optional)" />
      )}
      <div className="flex flex-wrap items-center gap-1">
        {running ? (
          <Button variant="danger" onClick={cancel} disabled={mine?.status === "cancelling"}>
            <Square /> {mine?.status === "cancelling" ? "Cancelling…" : "Cancel Claude run"}
          </Button>
        ) : (
          <Tip
            content={
              !claude?.available ? "Claude Code CLI not found in the container" :
              otherBusy ? `Claude is working on ${claude?.active?.slug} (one run at a time)` :
              !pending.length && !instruction.trim() ? "Nothing to apply: add a requirement, a request or an instruction" :
              `Runs “${detail.claude_command}” headless (max ${claude?.max_turns} turns)`
            }
          >
            <span>
              <Button onClick={start} disabled={!canStart}>
                <Bot /> {placeholder ? "Generate with Claude" : "Apply changes with Claude"}
              </Button>
            </span>
          </Tip>
        )}
        {!running && (
          <Button variant="ghost" size="sm" onClick={() => setShowInstr(!showInstr)}>+ instruction</Button>
        )}
        <Tip content="Fallback: copy the command for the Claude chat in VS Code">
          <Button variant="outline" size="sm" onClick={copy}>
            <Copy /> Copy cmd for VS Code
          </Button>
        </Tip>
      </div>
      {mine && (
        <button type="button" className="self-start text-[11px] text-muted-foreground hover:underline" onClick={() => setLogOpen(true)}>
          last run: {mine.status} · {mine.events.length} events — show log
        </button>
      )}
      {claude?.note && !claude.available && <p className="text-[11px] text-muted-foreground">{claude.note}</p>}
    </div>
  );
}

function Downloads() {
  const { detail } = useStore();
  if (!detail || !detail.outputs.length) return null;
  const outs = detail.outputs.map((o) => o.path);
  const stl = outs.filter((p) => p.endsWith(".stl"));
  const step = outs.filter((p) => p.endsWith(".step"));
  const svg = outs.filter((p) => p.endsWith(".svg") && p.includes("drawing_"));
  const name = (p: string) => p.split("/").pop() ?? p;
  const group = (label: string, list: string[], tip: string) =>
    list.length > 0 && (
      <div className="flex flex-wrap items-center gap-1">
        <Tip content={tip}><span className="w-9 cursor-default text-[11px] text-muted-foreground">{label}</span></Tip>
        {list.map((p) => (
          <a key={p} href={fileUrl(detail.slug, p)} download className="inline-flex items-center gap-0.5 rounded border border-border px-1.5 py-0.5 text-[11px] hover:bg-muted">
            <FileDown className="size-3" />{name(p)}
          </a>
        ))}
      </div>
    );
  return (
    <div className="mt-2 flex flex-col gap-1 border-t border-border pt-2">
      {group("STL", stl, "per part, in print orientation")}
      {group("STEP", step, "per part and assembly, design orientation")}
      {group("SVG", svg, "technical drawings")}
      <a href={`/api/projects/${encodeURIComponent(detail.slug)}/outputs.zip`} className="inline-flex items-center gap-1 self-start text-[11px] hover:underline">
        <Download className="size-3" /> all outputs (.zip)
      </a>
    </div>
  );
}
