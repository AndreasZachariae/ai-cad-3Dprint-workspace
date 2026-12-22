// Model and effort of a headless Claude run (D-054): the new-project and the change dialog
// show which model and effort the run will use, preselect the recommended preset for the
// kind of run (backend: claude_runs.RECOMMENDED) and let the owner pick another one.
import { Bot, RotateCcw } from "lucide-react";
import { useState } from "react";
import type { ClaudeInfo, RunEvent, RunKind } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useStore } from "@/store";
import { Select } from "./ui/input";

export interface ClaudeChoice {
  model: string;
  effort: string;
}

/** The chosen model and effort: the recommended preset until the owner picks another. */
export function useClaudeChoice(kind: RunKind) {
  const { claude } = useStore();
  const preset = claude?.recommended?.[kind] ?? null;
  const [own, setOwn] = useState<ClaudeChoice | null>(null);
  const value: ClaudeChoice | null = own ?? (preset ? { model: preset.model, effort: preset.effort } : null);
  const custom = own !== null && (own.model !== preset?.model || own.effort !== preset?.effort);
  return {
    kind,
    value,
    preset,
    custom,
    set: (patch: Partial<ClaudeChoice>) => value && setOwn({ ...value, ...patch }),
    reset: () => setOwn(null),
  };
}

export type ClaudeChoiceState = ReturnType<typeof useClaudeChoice>;

export function modelLabel(claude: ClaudeInfo | null, id: string | null | undefined): string {
  if (!id) return "CLI default";
  return claude?.models?.find((m) => m.id === id)?.label ?? id;
}

/** Usage relative to Opus, for the model list ("Sonnet · 0.5× usage"): API price ratio,
 * which on a Claude plan is how much faster the usage limits run down. */
function costText(cost: number): string {
  if (cost === 1) return "";
  return cost >= 0.1 ? ` · ${cost}× usage` : " · <0.1× usage";
}

export function ClaudeOptions({ choice, disabled }: { choice: ClaudeChoiceState; disabled?: boolean }) {
  const { claude } = useStore();
  if (!claude?.models?.length || !choice.value) return null;
  const { value, preset } = choice;
  const model = claude.models.find((m) => m.id === value.model);
  const effort = claude.efforts.find((e) => e.id === value.effort);
  return (
    <div className="flex flex-col gap-1 rounded-md border border-border bg-panel p-2" data-testid="claude-options">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <Bot className="size-3.5 text-primary" />
        <span className="font-medium">Claude</span>
        <Select
          value={value.model}
          onChange={(e) => choice.set({ model: e.target.value })}
          aria-label="Model"
          disabled={disabled}
        >
          {claude.models.map((m) => (
            <option key={m.id} value={m.id}>
              {m.label}
              {costText(m.cost)}
              {m.id === preset?.model ? " (recommended)" : ""}
            </option>
          ))}
        </Select>
        <span className="text-muted-foreground">effort</span>
        <Select
          value={value.effort}
          onChange={(e) => choice.set({ effort: e.target.value })}
          aria-label="Effort"
          disabled={disabled}
        >
          {claude.efforts.map((e) => (
            <option key={e.id} value={e.id}>
              {e.id}
              {e.id === preset?.effort ? " (recommended)" : ""}
            </option>
          ))}
        </Select>
        {choice.custom ? (
          <button type="button" className="ml-auto flex items-center gap-1 text-[11px] text-primary hover:underline" onClick={choice.reset}>
            <RotateCcw className="size-3" /> recommended: {modelLabel(claude, preset?.model)} · {preset?.effort}
          </button>
        ) : (
          <span className="ml-auto rounded bg-ok/15 px-1.5 py-px text-[10px] text-ok">recommended</span>
        )}
      </div>
      <p className="text-[11px] text-muted-foreground">
        {choice.custom ? (
          <>
            {model?.label}: {model?.hint} Effort {value.effort}: {effort?.hint}.
          </>
        ) : (
          preset?.why
        )}
      </p>
      {claude.note && (
        <p className={cn("text-[10px] leading-tight", claude.billing === "api_key" ? "text-warn" : "text-muted-foreground")} data-testid="claude-billing">
          {claude.note}
        </p>
      )}
    </div>
  );
}

/** "Opus · high" for a run, from its first status event (and the exact model id from init). */
export function runModelText(claude: ClaudeInfo | null, events: RunEvent[]): string | null {
  const start = events.find((e) => e.kind === "status" && e.status === "running");
  const init = events.find((e) => e.kind === "init");
  if (!start && !init) return null;
  const alias = (start?.model as string | null | undefined) ?? null;
  const effort = (start?.effort as string | null | undefined) ?? null;
  const parts = [modelLabel(claude, alias)];
  if (effort) parts.push(effort);
  const exact = init?.model ? ` (${init.model})` : "";
  return parts.join(" · ") + exact;
}
