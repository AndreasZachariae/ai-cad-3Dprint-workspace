// Thin fetch wrappers for the backend API (spec §13.4, decisions D-037).
import type {
  AppConfig,
  BuildJob,
  ChangeRequest,
  ClaudeInfo,
  ClaudeRun,
  PrintSettings,
  ProjectDetail,
  ProjectSummary,
  QuestionSet,
  Requirement,
  RequirementKind,
  RequirementStatus,
  Check,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const res = await fetch(url, init);
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail))
        message = data.detail
          .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).join(".")}: ${d.msg}`)
          .join("; ");
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

/** `project_summary` leaves out parts/checks/requirements before the first build. */
function normSummary(p: ProjectSummary): ProjectSummary {
  return { ...p, parts: p.parts ?? [], checks: p.checks ?? null, requirements: p.requirements ?? null, generated_at: p.generated_at ?? null };
}
const P = (slug: string) => `/api/projects/${enc(slug)}`;

/** URL of a project file (input/, output/, requests/, top-level text files). */
export function fileUrl(slug: string, path: string, bust?: string | number): string {
  const url = `${P(slug)}/files/${path.split("/").map(enc).join("/")}`;
  return bust !== undefined ? `${url}?v=${enc(String(bust))}` : url;
}

export function thumbUrl(slug: string, name: string, bust?: string | number): string {
  const url = `${P(slug)}/thumbs/${enc(name)}`;
  return bust !== undefined ? `${url}?v=${enc(String(bust))}` : url;
}

export const api = {
  config: () => request<AppConfig>("GET", "/api/config"),
  claude: () => request<ClaudeInfo>("GET", "/api/claude"),
  projects: async () => (await request<ProjectSummary[]>("GET", "/api/projects")).map(normSummary),
  project: async (slug: string) => {
    const d = await request<ProjectDetail>("GET", P(slug));
    return { ...d, summary: normSummary(d.summary), stale: d.stale ?? [] };
  },
  createProject: (form: FormData) =>
    request<{ slug: string; detail: ProjectDetail; request: ChangeRequest | null }>(
      "POST",
      "/api/projects",
      form,
    ),
  patchProject: (
    slug: string,
    patch: {
      name?: string;
      purpose?: string;
      status?: string;
      print?: Partial<Omit<PrintSettings, "orientation">> & {
        orientation?: Record<string, string | null>;
      };
      params?: Record<string, number | string | boolean | null>;
      note?: string;
    },
  ) => request<{ warnings: string[]; request: ChangeRequest | null }>("PATCH", P(slug), patch),
  addRequirement: (
    slug: string,
    body: { text: string; kind: RequirementKind; check?: Check | null; note?: string },
  ) =>
    request<{ requirement: Requirement; request: ChangeRequest | null }>(
      "POST",
      `${P(slug)}/requirements`,
      body,
    ),
  patchRequirement: (
    slug: string,
    rid: string,
    body: {
      text?: string;
      kind?: RequirementKind;
      check?: Check | null;
      status?: RequirementStatus;
      evidence?: string;
      confirm?: boolean;
      note?: string;
    },
  ) =>
    request<{ requirement: Requirement; request: ChangeRequest | null }>(
      "PATCH",
      `${P(slug)}/requirements/${enc(rid)}`,
      body,
    ),
  archiveRequirement: (slug: string, rid: string, note = "") =>
    request<{ requirement: Requirement }>(
      "DELETE",
      `${P(slug)}/requirements/${enc(rid)}?note=${enc(note)}`,
    ),
  addRequest: (slug: string, summary: string, body: string) =>
    request<ChangeRequest>("POST", `${P(slug)}/requests`, { summary, body }),
  /** A change from the change dialog: text plus photos/refs saved to input/ (D-054). */
  addRequestWithFiles: (slug: string, body: string, files: File[]) => {
    const form = new FormData();
    form.append("body", body);
    for (const f of files) form.append("files", f, f.name);
    return request<{ request: ChangeRequest; uploads: { name: string; path: string; kind: string }[] }>(
      "POST",
      `${P(slug)}/requests/with-files`,
      form,
    );
  },
  /** The owner's answers to a question set; with `run`, Claude continues right away (D-061). */
  answerQuestions: (
    slug: string,
    file: string,
    body: {
      answers: Record<string, number | string | string[] | null>;
      comments?: Record<string, string>;
      comment?: string;
      run?: { model?: string; effort?: string } | null;
    },
  ) =>
    request<{ questions: QuestionSet; run: ClaudeRun | null }>(
      "POST",
      `${P(slug)}/questions/${enc(file)}/answers`,
      body,
    ),
  upload: (slug: string, files: File[]) => {
    const form = new FormData();
    for (const f of files) form.append("files", f, f.name);
    return request<{ uploads: { name: string; path: string; kind: string }[] }>(
      "POST",
      `${P(slug)}/uploads`,
      form,
    );
  },
  build: (slug: string) => request<BuildJob>("POST", `${P(slug)}/build`),
  scene: async (slug: string) => {
    const res = await fetch(`${P(slug)}/scene`, { cache: "no-store" });
    if (res.status === 404) return null;
    if (!res.ok) throw new ApiError(res.status, `scene: ${res.status}`);
    return res.json();
  },
  runs: (slug: string) => request<ClaudeRun[]>("GET", `${P(slug)}/claude-runs`),
  run: (slug: string, id: string, after = 0) =>
    request<ClaudeRun>("GET", `${P(slug)}/claude-runs/${enc(id)}?after=${after}`),
  startRun: (slug: string, opts: { instruction?: string; model?: string; effort?: string } = {}) =>
    request<ClaudeRun>("POST", `${P(slug)}/claude-runs`, opts),
  cancelRun: (slug: string, id: string) =>
    request<ClaudeRun>("DELETE", `${P(slug)}/claude-runs/${enc(id)}`),
  text: async (slug: string, path: string) => {
    const res = await fetch(fileUrl(slug, path), { cache: "no-store" });
    if (!res.ok) return null;
    return res.text();
  },
};
