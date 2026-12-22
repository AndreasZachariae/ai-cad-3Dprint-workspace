// Live log of the headless Claude run (spec §13.3): assistant text and tool calls, condensed
// by the backend (D-038); cancel button; collapsible. "Copy" puts the whole log on the
// clipboard as plain text, to paste into a chat with Claude.
import { Bot, Check, ChevronDown, ChevronUp, Copy, Loader2, ShieldAlert, Square, Terminal, TriangleAlert, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { RunEvent } from "@/lib/types";
import { cn, copyText } from "@/lib/utils";
import { type RunState, useStore } from "@/store";
import { runModelText } from "../ClaudeOptions";
import { Button } from "../ui/button";

export function RunLog() {
  const { run, slug, logOpen, setLogOpen, act, notify, claude } = useStore();
  const [copied, setCopied] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const mine = run && run.slug === slug ? run : null;
  const running = mine && (mine.status === "running" || mine.status === "cancelling");
  useEffect(() => {
    if (logOpen) end.current?.scrollIntoView({ block: "end" });
  }, [mine?.events.length, logOpen]);
  if (!mine) return null;
  const statusColor =
    mine.status === "succeeded" ? "text-ok" : mine.status === "failed" || mine.status === "interrupted" ? "text-bad" : mine.status === "cancelled" ? "text-warn" : "text-proposed";

  return (
    <div className={cn("flex shrink-0 flex-col border-t border-border bg-panel", logOpen ? "h-[38%] min-h-40" : "h-7")}>
      <div className="flex h-7 shrink-0 items-center gap-2 px-2">
        <button type="button" className="flex flex-1 items-center gap-1.5 text-[11px] font-semibold tracking-wider text-muted-foreground uppercase" onClick={() => setLogOpen(!logOpen)} aria-expanded={logOpen}>
          {logOpen ? <ChevronDown className="size-3" /> : <ChevronUp className="size-3" />}
          Run log
          <span className={cn("normal-case tracking-normal", statusColor)}>
            {running && <Loader2 className="mr-1 inline size-3 animate-spin" />}
            {mine.status}
          </span>
          <span className="truncate font-normal normal-case tracking-normal">
            {runModelText(claude, mine.events) ? `· ${runModelText(claude, mine.events)} ` : ""}· {mine.id} · {mine.events.length} events
          </span>
        </button>
        <Button
          size="sm"
          variant="ghost"
          title="Copy the whole run log as text"
          data-testid="run-log-copy"
          onClick={() =>
            copyText(runLogText(mine)).then(
              () => {
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              },
              (err) => notify(`Copy failed: ${err}`, "error"),
            )
          }
        >
          {copied ? <Check /> : <Copy />} {copied ? "Copied" : "Copy"}
        </Button>
        {running && (
          <Button size="sm" variant="danger" disabled={mine.status === "cancelling"} onClick={() => act(() => api.cancelRun(mine.slug, mine.id), "Cancelling")}>
            <Square /> Cancel
          </Button>
        )}
      </div>
      {logOpen && (
        <div className="flex-1 overflow-auto px-2 pb-2 font-mono text-[11px] select-text" data-testid="run-log">
          {mine.events.map((e) => <LogLine key={e.seq} e={e} />)}
          <div ref={end} />
        </div>
      )}
    </div>
  );
}

function LogLine({ e }: { e: RunEvent }) {
  const time = e.time?.slice(11, 19);
  const head = <span className="mr-2 text-muted-foreground/70">{time}</span>;
  switch (e.kind) {
    case "status":
      return <div className="py-0.5 text-proposed">{head}● {e.status}{e.prompt ? ` — ${e.prompt}` : ""}{e.model || e.effort ? ` · model ${e.model ?? "default"} · effort ${e.effort ?? "default"}` : ""}{e.exit_code !== undefined && e.exit_code !== null ? ` (exit ${e.exit_code})` : ""}</div>;
    case "init":
      return <div className="py-0.5 text-muted-foreground">{head}session {String(e.session_id ?? "").slice(0, 8)} · {e.model} · {String(e.permission_mode ?? "")}</div>;
    case "text":
      return <div className="flex gap-1 py-0.5 font-sans text-xs whitespace-pre-wrap">{head}<Bot className="mt-0.5 size-3 shrink-0 text-primary" /><span>{e.text}</span></div>;
    case "tool":
      return <div className="flex gap-1 py-0.5">{head}{e.name === "Bash" ? <Terminal className="mt-0.5 size-3 shrink-0 text-info" /> : <Wrench className="mt-0.5 size-3 shrink-0 text-info" />}<span className="text-info">{e.name}</span><span className="break-all whitespace-pre-wrap">{e.summary}</span></div>;
    case "tool_result":
      if (e.denied) {
        // Refused before it ran (permission rules or the guard hook); Claude sees why and
        // usually retries another way, so this is a warning, not a failed run.
        return (
          <div className="py-0.5 pl-[5.5em] text-warn">
            <ShieldAlert className="mr-1 inline size-3" />
            Not run: <span className="whitespace-pre-wrap">{e.preview}</span>
            <span className="text-muted-foreground"> (refused by Claude Code's permission check; Claude retries another way)</span>
          </div>
        );
      }
      // Errors start expanded, so their full text can be read and selected.
      return (
        <details open={e.is_error} className={cn("py-0.5 pl-[5.5em]", e.is_error ? "text-bad" : "text-muted-foreground")}>
          <summary className="cursor-pointer truncate">{e.is_error && <TriangleAlert className="mr-1 inline size-3" />}{(e.preview ?? "").split("\n")[0] || "(no output)"}</summary>
          <pre className="whitespace-pre-wrap">{e.preview}</pre>
        </details>
      );
    case "result":
      return <div className={cn("py-0.5 font-sans text-xs", e.is_error ? "text-bad" : "text-ok")}>{head}■ result: {e.num_turns} turns · {e.duration_ms ? `${(e.duration_ms / 1000).toFixed(0)} s` : ""}{e.total_cost_usd ? ` · $${e.total_cost_usd.toFixed(2)}` : ""}{e.text ? <div className="whitespace-pre-wrap text-foreground">{e.text}</div> : null}</div>;
    default:
      return <div className="py-0.5 text-muted-foreground">{head}{e.kind}</div>;
  }
}

/** The run log as plain text: one line per event, results indented under their call. */
export function runLogText(run: RunState): string {
  const lines = [
    `Claude run ${run.id} · project ${run.slug} · ${run.status}`,
    `Full log: projects/${run.slug}/output/runs/${run.id}.stream.jsonl`,
    "",
  ];
  const indent = (text: string, pad: string) => text.split("\n").map((l) => pad + l).join("\n");
  for (const e of run.events) {
    const time = e.time?.slice(11, 19) ?? "";
    switch (e.kind) {
      case "status":
        lines.push(`${time} ● ${e.status}${e.prompt ? ` — ${e.prompt}` : ""}${e.model || e.effort ? ` · model ${e.model ?? "default"} · effort ${e.effort ?? "default"}` : ""}${e.exit_code !== undefined && e.exit_code !== null ? ` (exit ${e.exit_code})` : ""}`);
        break;
      case "init":
        lines.push(`${time} session ${String(e.session_id ?? "")} · ${e.model} · ${String(e.permission_mode ?? "")}`);
        break;
      case "text":
        lines.push(`${time} Claude: ${indent(e.text ?? "", "  ").trimStart()}`);
        break;
      case "tool":
        lines.push(`${time} [${e.name}] ${e.summary ?? ""}`);
        break;
      case "tool_result": {
        const tag = e.denied ? "NOT RUN (permission check): " : e.is_error ? "ERROR: " : "";
        lines.push(indent(tag + (e.preview || "(no output)"), "    "));
        break;
      }
      case "result":
        lines.push(`${time} ■ result: ${e.is_error ? "error" : "ok"} · ${e.num_turns ?? "?"} turns${e.duration_ms ? ` · ${(e.duration_ms / 1000).toFixed(0)} s` : ""}`);
        if (e.text) lines.push(e.text);
        break;
      default:
        lines.push(`${time} ${e.kind}`);
    }
  }
  return lines.join("\n") + "\n";
}
