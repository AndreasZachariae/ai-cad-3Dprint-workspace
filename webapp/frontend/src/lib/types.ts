// Shapes of the backend's JSON (webapp/backend, decisions D-037). Responses mirror
// cadlib.schema (project.yaml), report.json and params.json; only the fields the UI uses.

export type ProjectStatus = "draft" | "in-progress" | "done" | "archived";
export type RequirementKind = "dimension" | "fit" | "load" | "feature" | "constraint" | "note";
export type RequirementStatus = "open" | "met" | "violated" | "unverifiable" | "archived";

export type Check = { type: string; [key: string]: unknown };

export interface Requirement {
  id: string;
  text: string;
  kind: RequirementKind;
  added: string | null;
  source: "user" | "claude";
  check: Check | null;
  status: RequirementStatus;
  evidence: string;
}

export interface PrintSettings {
  printer: string;
  material: string;
  nozzle_mm: number;
  orientation: Record<string, string>;
  allow_multiple_solids: string[];
}

export interface ProjectFile {
  name: string;
  slug: string;
  created: string;
  status: ProjectStatus;
  purpose: string;
  print: PrintSettings;
  requirements: Requirement[];
  params: Record<string, number | string | boolean>;
}

export interface CheckCounts {
  passed: number;
  errors: number;
  warnings: number;
  info: number;
  skipped: number;
}

export interface RequirementCounts {
  met: number;
  violated: number;
  open: number;
  unverifiable: number;
  proposed: number;
}

export interface ProjectSummary {
  slug: string;
  name: string;
  status: ProjectStatus;
  material: string;
  pending_requests: number;
  build: string; // ok | failed | never | stale ...
  parts: string[];
  checks: CheckCounts | null;
  requirements: RequirementCounts | null;
  generated_at: string | null;
  building?: boolean;
  claude_running?: boolean;
  /** Questions in Claude's open question sets, waiting for the owner (D-061). */
  open_questions?: number | null;
  /** Question sets the owner answered and Claude has not used yet. */
  answered_questions?: number | null;
}

export interface ParamSpec {
  name: string;
  type: "float" | "int" | "bool" | "str";
  default: number | string | boolean;
  value: number | string | boolean;
  min: number | null;
  max: number | null;
  step: number | null;
  unit: string;
  doc: string;
  choices: (string | number)[] | null;
}

export interface ParamsJson {
  schema: ParamSpec[];
  overrides: Record<string, unknown>;
}

export interface BBox {
  min: number[];
  max: number[];
  size: number[];
}

export interface OrientationCandidate {
  name: string;
  size_mm: number[];
  overhang_mm2: number;
  support_mm3: number;
  bed_contact_mm2: number;
  printer: string | null;
}

export interface ReportPart {
  name: string;
  valid: boolean;
  solids: number;
  bbox: BBox;
  volume_mm3: number;
  mass_g: number;
  orientation?: {
    spec: string;
    chosen: string;
    rotation_deg: number[];
    rationale: string;
    candidates: OrientationCandidate[];
  };
}

export interface ReportCheck {
  id: string;
  name: string;
  severity: "error" | "warning" | "info";
  status: "pass" | "fail" | "skip";
  message: string;
  part: string | null;
  details: Record<string, unknown>;
}

export interface ReportRequirement {
  id: string;
  text: string;
  kind: RequirementKind;
  source: "user" | "claude";
  proposed: boolean;
  declared_status: RequirementStatus;
  check: Check | null;
  status: RequirementStatus;
  evidence: string;
}

export interface StrengthCase {
  name?: string;
  requirement?: string | null;
  utilization?: number;
  [key: string]: unknown;
}

/** report.json → build.error when a build fails (cadlib.pipeline): an object, not a string. */
export interface BuildError {
  stage: string;
  type: string;
  message: string;
  file?: string | null;
  line?: number | null;
  excerpt?: string;
  traceback?: string;
}

export interface Report {
  generated_at: string;
  mode: string;
  ok: boolean;
  build: { status: string; error: BuildError | string | null; warnings: string[]; duration_s: number };
  parts: ReportPart[];
  assembly: { bbox: BBox; volume_mm3: number; mass_g: number } | null;
  checks: ReportCheck[];
  requirements: ReportRequirement[];
  summary: { checks: CheckCounts; requirements: RequirementCounts };
  print: PrintSettings;
  material: { id: string; name: string; density_g_cm3: number } | null;
  strength: StrengthCase[];
  drawings: { part: string; file: string; png: string | null }[];
  renders: string[];
  measures: Record<string, number>;
}

/** One of Claude's questions to the owner (cadlib/questions.py, docs/questions.md). */
export interface Question {
  id: string;
  type: "measure" | "choice" | "text";
  text: string;
  detail: string;
  /** Project-relative image path (input/images/... or questions/<set>/<id>.png). */
  image: string | null;
  unit: string | null;
  estimate: number | null;
  min: number | null;
  max: number | null;
  options: { label: string; detail: string }[];
  multiple: boolean;
  other: boolean;
  recommended: string | null;
  answer: number | string | string[] | null;
  comment: string;
}

export interface QuestionSet {
  file: string;
  status: "open" | "answered" | "done";
  summary: string;
  intro: string;
  created: string | null;
  run: string | null;
  answered: string | null;
  comment: string;
  iteration: number | null;
  result: string;
  /** Saved photo measurements (measurements/<name>.yaml) the owner should check (D-063). */
  measurements?: string[];
  questions: Question[];
}

/** A length measured in a photo, `cad photo ... --save <name>` (D-063). */
export interface MeasurementValue {
  name: string;
  mm: number | null;
  length: number | null;
  unit: string;
}

export interface Measurement {
  name: string;
  /** measurements/<name>.yaml */
  file: string | null;
  /** measurements/<name>.png: the photo with the points used, the rectified view, close-ups. */
  image: string | null;
  photo: string;
  created: string;
  method: string;
  plane: string;
  resolution: string;
  values: MeasurementValue[];
}

export interface ChangeRequest {
  file: string;
  status: "pending" | "done";
  source: "web" | "chat";
  summary: string;
  created: string | null;
  iteration: number | null;
  result: string;
  body?: string;
}

export interface BuildJob {
  id: string;
  slug: string;
  started: string;
  status: "running" | "ok" | "errors" | "failed" | string;
  stages: { stage: string; seconds: number }[];
  summary: Record<string, unknown> | null;
  error: BuildError | string | null;
}

export interface RunEvent {
  seq: number;
  time: string;
  kind: "status" | "init" | "text" | "tool" | "tool_result" | "result" | string;
  status?: string;
  prompt?: string;
  text?: string;
  name?: string;
  summary?: string;
  preview?: string;
  is_error?: boolean;
  /** tool_result refused before it ran (permission rules, guard hook). */
  denied?: boolean;
  model?: string;
  num_turns?: number;
  duration_ms?: number;
  total_cost_usd?: number;
  result?: unknown;
  exit_code?: number | null;
  [key: string]: unknown;
}

export interface ClaudeRun {
  id: string;
  slug: string;
  prompt: string;
  max_turns: number;
  /** CLI alias (opus, sonnet, ...) and effort the run was started with; null: CLI default. */
  model?: string | null;
  effort?: string | null;
  started: string;
  status: "running" | "cancelling" | "succeeded" | "failed" | "cancelled" | "interrupted" | string;
  ended: string | null;
  exit_code: number | null;
  result: { is_error?: boolean; num_turns?: number; total_cost_usd?: number } | null;
  events: number;
  log?: RunEvent[];
}

export interface InputImage {
  name: string;
  path: string;
  size: number;
  thumbnail: string;
}

export interface InputRef {
  name: string;
  path: string;
  size: number;
  format: string;
  note: string | null;
}

export interface ProjectDetail {
  slug: string;
  /** Source files changed after the last build (model.py, project.yaml, analysis.py). */
  stale: string[];
  project: ProjectFile | null;
  error: string | null;
  warnings: string[];
  summary: ProjectSummary;
  report: Report | null;
  params: ParamsJson | null;
  inputs: { images: InputImage[]; refs: InputRef[]; notes: string | null };
  outputs: { path: string; size: number }[];
  requests: ChangeRequest[];
  /** Claude's question sets, oldest first (absent from a server older than D-061). */
  questions?: QuestionSet[];
  /** Saved photo measurements, newest first (absent from a server older than D-063). */
  measurements?: Measurement[];
  build: BuildJob | null;
  last_build: BuildJob | null;
  claude_run: ClaudeRun | null;
  claude_command: string;
}

export interface PrinterInfo {
  id: string;
  name: string;
  volume_mm: number[];
  enclosed: boolean;
  materials: string[];
}

export interface MaterialInfo {
  id: string;
  name: string;
  enclosure_required: boolean;
  density_g_cm3: number;
}

export interface AppConfig {
  printers: PrinterInfo[];
  printer_default: string;
  materials: MaterialInfo[];
  material_default: string;
  orientations: string[];
  requirement_kinds: RequirementKind[];
  requirement_statuses: RequirementStatus[];
  project_statuses: ProjectStatus[];
}

export interface ClaudeModel {
  id: string;
  /** The exact model id passed to `claude --model` ("claude-opus-5-6", D-059). */
  model: string;
  /** With the version: "Opus 5.6". */
  label: string;
  /** Cost per token relative to Opus. */
  cost: number;
  hint: string;
}

export interface ClaudePreset {
  model: string;
  effort: string;
  why: string;
}

/** What a run is for: picks the recommended model and effort (D-054). */
export type RunKind = "new" | "change" | "change_large";

export interface ClaudeInfo {
  available: boolean;
  command: string;
  max_turns: number;
  active: ClaudeRun | null;
  /** What headless runs are charged to: the Claude plan login or an API key (D-058). */
  billing?: "plan" | "api_key";
  note: string;
  /** Missing on a server started before D-054: then nothing can be chosen. */
  models?: ClaudeModel[];
  efforts?: { id: string; hint: string }[];
  recommended?: Record<RunKind, ClaudePreset>;
  /** `claude --version` of the CLI the runs use; outdated: older than min_cli (D-059). */
  cli_version?: string | null;
  min_cli?: string;
  cli_outdated?: boolean;
}

// --- SSE --------------------------------------------------------------------------------

export interface ProjectChangedEvent {
  slug: string;
  areas: string[];
  files: string[];
  count: number;
}

export interface BuildProgressEvent {
  slug: string;
  build_id: string;
  phase: "started" | "stage" | "finished";
  stage?: string;
  seconds?: number;
  status?: string;
  summary?: Record<string, unknown> | null;
  error?: BuildError | string | null;
}

export interface RunLogEvent {
  slug: string;
  run_id: string;
  event: RunEvent;
}

/** output/viewer/dims.json → dims[] (cadlib.drawing.scene_dims, D-052). Design coordinates. */
export interface SceneDim {
  kind: "linear" | "diameter";
  part: string;
  name: string;
  param: string | null;
  param_value: number | null;
  requirement: string | null;
  value: number;
  text: string;
  /** linear: measured points and the dimension line a-b beside the part */
  p1?: [number, number, number];
  p2?: [number, number, number];
  a?: [number, number, number];
  b?: [number, number, number];
  /** diameter: hole centres, axis, diameter */
  centers?: [number, number, number][];
  axis?: [number, number, number];
  diameter?: number;
}
