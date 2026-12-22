// Requirements (spec §13.3): kind badge, status icon, evidence tooltip, inline edit, add,
// archive, confirm proposed. The whole text is always shown (D-055: concise, but complete
// enough to decide on; nothing hidden behind a tooltip). Every change writes project.yaml +
// requirements.md and a pending request (backend, D-037), so Claude sees what changed since
// its last run.
import { Archive, Check as CheckIcon, Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import type { Check, Requirement, RequirementKind, ReportRequirement } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useStore } from "@/store";
import { ReqIcon, type ReqState } from "../status";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Input, Label, Select, Textarea } from "../ui/input";
import { Section } from "../ui/section";
import { Tip } from "../ui/tooltip";
import { CHECK_TYPES, describeCheck } from "./checks";

interface Row {
  req: Requirement;
  computed: ReportRequirement | null;
  state: ReqState;
}

export function RequirementsSection() {
  const { detail } = useStore();
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  if (!detail?.project) return null;
  const computed = new Map((detail.report?.requirements ?? []).map((r) => [r.id, r]));
  const rows: Row[] = detail.project.requirements.map((req) => {
    const c = computed.get(req.id) ?? null;
    let state: ReqState = req.status === "archived" ? "archived" : (c?.status ?? req.status);
    if (state !== "archived" && req.source === "claude") state = "proposed";
    return { req, computed: c, state };
  });
  const archived = rows.filter((r) => r.state === "archived");
  const visible = rows.filter((r) => showArchived || r.state !== "archived");

  return (
    <Section
      title={`Requirements (${rows.length - archived.length})`}
      right={
        archived.length > 0 && (
          <label className="flex items-center gap-1 text-[10px] text-muted-foreground">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
            archived ({archived.length})
          </label>
        )
      }
    >
      <ul className="flex flex-col">
        {visible.map((row) =>
          editing === row.req.id ? (
            <li key={row.req.id} className="py-1">
              <RequirementEditor slug={detail.slug} req={row.req} onDone={() => setEditing(null)} />
            </li>
          ) : (
            <RequirementRow key={row.req.id} row={row} slug={detail.slug} onEdit={() => setEditing(row.req.id)} />
          ),
        )}
      </ul>
      {adding ? (
        <div className="mt-1">
          <RequirementEditor slug={detail.slug} onDone={() => setAdding(false)} />
        </div>
      ) : (
        <Button variant="outline" size="sm" className="mt-1.5" onClick={() => setAdding(true)}>
          <Plus /> Add requirement
        </Button>
      )}
    </Section>
  );
}

function RequirementRow({ row, slug, onEdit }: { row: Row; slug: string; onEdit: () => void }) {
  const { act, reloadDetail } = useStore();
  const { req, computed, state } = row;
  const evidence = computed?.evidence || req.evidence;
  const tip = [
    `Status: ${state === "proposed" ? `proposed by Claude (${computed?.status ?? req.status})` : state}`,
    evidence && `Evidence: ${evidence}`,
    req.check && `Check: ${describeCheck(req.check)}`,
    req.added && `Added ${req.added}`,
  ]
    .filter(Boolean)
    .join("\n");
  const archive = async () => {
    if (!window.confirm(`Archive ${req.id}? Ids are never reused; it stays in project.yaml as archived.`)) return;
    if (await act(() => api.archiveRequirement(slug, req.id), `${req.id} archived`)) reloadDetail();
  };
  const confirm = async () => {
    if (await act(() => api.patchRequirement(slug, req.id, { confirm: true }), `${req.id} confirmed`)) reloadDetail();
  };
  return (
    <li className={cn("group flex items-start gap-1.5 rounded px-1 py-1 hover:bg-muted", state === "archived" && "opacity-60")}>
      <span className="w-6 shrink-0 pt-px font-mono text-[11px] text-muted-foreground">{req.id}</span>
      <Badge className="mt-px w-[74px] shrink-0 justify-center text-[9px]">{req.kind}</Badge>
      <Tip content={tip}>
        <span className={cn("flex-1 cursor-default", state === "archived" && "line-through")}>
          {state === "proposed" && <span className="mr-1 text-[11px] text-proposed italic">(proposed)</span>}
          {req.text}
        </span>
      </Tip>
      <span className="flex shrink-0 items-center gap-0.5">
        {state !== "archived" && (
          <span className="invisible flex items-center gap-0.5 group-hover:visible">
            {state === "proposed" && (
              <Tip content="Confirm (source: user)">
                <button type="button" className="rounded p-0.5 hover:bg-background" onClick={confirm} aria-label={`Confirm ${req.id}`}>
                  <CheckIcon className="size-3.5 text-ok" />
                </button>
              </Tip>
            )}
            <Tip content="Edit">
              <button type="button" className="rounded p-0.5 hover:bg-background" onClick={onEdit} aria-label={`Edit ${req.id}`}>
                <Pencil className="size-3.5" />
              </button>
            </Tip>
            <Tip content="Archive">
              <button type="button" className="rounded p-0.5 hover:bg-background" onClick={archive} aria-label={`Archive ${req.id}`}>
                <Archive className="size-3.5" />
              </button>
            </Tip>
          </span>
        )}
        <Tip content={tip}>
          <span className="flex items-center">
            <ReqIcon state={state === "proposed" ? ((computed?.status as ReqState) ?? "open") : state} />
          </span>
        </Tip>
      </span>
    </li>
  );
}

type Draft = Record<string, string | boolean>;

function checkToDraft(check: Check | null): { type: string; draft: Draft } {
  if (!check) return { type: "", draft: {} };
  const draft: Draft = {};
  for (const [k, v] of Object.entries(check)) {
    if (k === "type" || v === null || v === undefined) continue;
    if (Array.isArray(v)) v.forEach((x, i) => (draft[`${k}.${i}`] = x === null ? "" : String(x)));
    else draft[k] = typeof v === "boolean" ? v : String(v);
  }
  return { type: check.type, draft };
}

function draftToCheck(type: string, draft: Draft): Check | null {
  if (!type) return null;
  const spec = CHECK_TYPES[type];
  const out: Check = { type };
  for (const f of spec.fields) {
    if (f.kind === "xyz") {
      const vals = [0, 1, 2].map((i) => String(draft[`${f.key}.${i}`] ?? "").trim());
      if (vals.some((v) => v !== "")) out[f.key] = vals.map((v) => (v === "" ? null : Number(v)));
    } else if (f.kind === "bool") {
      if (draft[f.key]) out[f.key] = true;
    } else {
      const v = String(draft[f.key] ?? "").trim();
      if (v === "") continue;
      out[f.key] = f.kind === "number" || f.kind === "int" ? Number(v) : v;
    }
  }
  return out;
}

function RequirementEditor({ slug, req, onDone }: { slug: string; req?: Requirement; onDone: () => void }) {
  const { config, act, reloadDetail } = useStore();
  const init = checkToDraft(req?.check ?? null);
  const [text, setText] = useState(req?.text ?? "");
  const [kind, setKind] = useState<RequirementKind>(req?.kind ?? "dimension");
  const [type, setType] = useState(init.type);
  const [draft, setDraft] = useState<Draft>(init.draft);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    const check = draftToCheck(type, draft);
    const ok = req
      ? await act(() => api.patchRequirement(slug, req.id, { text, kind, check, note }), `${req.id} updated — pending request created`)
      : await act(() => api.addRequirement(slug, { text, kind, check, note }), "Requirement added — pending request created");
    setBusy(false);
    if (ok) {
      await reloadDetail();
      onDone();
    }
  };

  const spec = type ? CHECK_TYPES[type] : null;
  return (
    <form
      className="flex flex-col gap-1.5 rounded-md border border-border bg-panel p-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) save();
      }}
    >
      <div className="flex items-start gap-1">
        <Select value={kind} onChange={(e) => setKind(e.target.value as RequirementKind)} aria-label="Kind">
          {(config?.requirement_kinds ?? []).map((k) => (
            <option key={k}>{k}</option>
          ))}
        </Select>
        <Textarea
          className="flex-1"
          rows={Math.min(6, Math.max(2, Math.ceil(text.length / 55)))}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
              e.preventDefault();
              if (text.trim()) save();
            }
          }}
          placeholder="What must hold, with the numbers and the assumptions that matter (Ctrl+Enter saves)"
          autoFocus
          aria-label="Requirement text"
        />
      </div>
      <div className="flex items-center gap-1">
        <Label className="w-12">Check</Label>
        <Select className="flex-1" value={type} onChange={(e) => setType(e.target.value)} aria-label="Check type">
          <option value="">none (Claude adds one if it can)</option>
          {Object.entries(CHECK_TYPES).map(([k, v]) => (
            <option key={k} value={k}>{v.label}</option>
          ))}
        </Select>
      </div>
      {spec && (
        <div className="grid grid-cols-2 gap-x-2 gap-y-1">
          {spec.fields.map((f) =>
            f.kind === "xyz" ? (
              <div key={f.key} className="col-span-2 flex items-center gap-1">
                <Label className="w-28 shrink-0">{f.label}</Label>
                {[0, 1, 2].map((i) => (
                  <Input key={i} className="w-0 flex-1" inputMode="decimal" value={String(draft[`${f.key}.${i}`] ?? "")} placeholder={"XYZ"[i]} onChange={(e) => setDraft({ ...draft, [`${f.key}.${i}`]: e.target.value })} aria-label={`${f.key} ${"XYZ"[i]}`} />
                ))}
              </div>
            ) : f.kind === "bool" ? (
              <label key={f.key} className="flex items-center gap-1 text-xs">
                <input type="checkbox" checked={Boolean(draft[f.key])} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.checked })} />
                {f.label}
              </label>
            ) : (
              <div key={f.key} className="flex items-center gap-1">
                <Label className="w-20 shrink-0 truncate" title={f.label}>{f.label}{f.required && " *"}</Label>
                <Input className="w-0 flex-1" inputMode={f.kind === "text" ? "text" : "decimal"} value={String(draft[f.key] ?? "")} placeholder={f.hint} required={f.required} onChange={(e) => setDraft({ ...draft, [f.key]: e.target.value })} aria-label={f.key} />
              </div>
            ),
          )}
        </div>
      )}
      <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional note for Claude (quoted in requirements.md and the request)" />
      <div className="flex justify-end gap-1">
        <Button variant="outline" size="sm" onClick={onDone}>Cancel</Button>
        <Button type="submit" size="sm" disabled={!text.trim() || busy}>{req ? "Save" : "Add"}</Button>
      </div>
    </form>
  );
}
