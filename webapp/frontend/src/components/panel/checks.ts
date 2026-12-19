// Field specs of the requirement check types (cadlib.schema, D-024), for the check editor.
export type FieldKind = "number" | "text" | "bool" | "xyz" | "int";
export interface FieldSpec {
  key: string;
  label: string;
  kind: FieldKind;
  required?: boolean;
  hint?: string;
}

export const CHECK_TYPES: Record<string, { label: string; fields: FieldSpec[] }> = {
  bbox: {
    label: "bbox — overall size",
    fields: [
      { key: "part", label: "part (empty = assembly)", kind: "text" },
      { key: "max_mm", label: "max X/Y/Z mm", kind: "xyz" },
      { key: "min_mm", label: "min X/Y/Z mm", kind: "xyz" },
      { key: "tol_mm", label: "tol mm", kind: "number" },
    ],
  },
  dimension: {
    label: "dimension — a measured value",
    fields: [
      { key: "value", label: "value", kind: "text", required: true, hint: "param:<name> or measure:<name>" },
      { key: "target_mm", label: "target mm", kind: "number" },
      { key: "min_mm", label: "min mm", kind: "number" },
      { key: "max_mm", label: "max mm", kind: "number" },
      { key: "tol_mm", label: "tol mm", kind: "number" },
    ],
  },
  clearance: {
    label: "clearance — fit between two sizes",
    fields: [
      { key: "clearance_mm", label: "clearance mm", kind: "number", required: true },
      { key: "hole", label: "hole", kind: "text", hint: "measure:<name>" },
      { key: "shaft", label: "shaft", kind: "text", hint: "measure:<name>" },
      { key: "value", label: "or value", kind: "text", hint: "param:/measure: gap" },
      { key: "per_side", label: "per side", kind: "bool" },
      { key: "tol_mm", label: "tol mm", kind: "number" },
    ],
  },
  hole: {
    label: "hole — diameter and count",
    fields: [
      { key: "part", label: "part", kind: "text", required: true },
      { key: "diameter_mm", label: "diameter mm", kind: "number", required: true },
      { key: "count", label: "count", kind: "int" },
      { key: "tol_mm", label: "tol mm", kind: "number" },
    ],
  },
  ref_clearance: {
    label: "ref_clearance — distance to a reference file",
    fields: [
      { key: "part", label: "part", kind: "text", required: true },
      { key: "ref", label: "ref file", kind: "text", required: true, hint: "file in input/refs" },
      { key: "min_mm", label: "min mm", kind: "number" },
    ],
  },
  load: {
    label: "load — strength hand calculation",
    fields: [
      { key: "force_N", label: "force N", kind: "number", required: true },
      { key: "safety_factor", label: "safety factor", kind: "number" },
    ],
  },
};

/** One-line description of a check, for the requirement list. */
export function describeCheck(check: { type: string; [k: string]: unknown } | null): string {
  if (!check) return "";
  const parts = Object.entries(check)
    .filter(([k, v]) => k !== "type" && v !== null && v !== undefined && v !== false)
    .map(([k, v]) => `${k}=${Array.isArray(v) ? `[${v.map((x) => x ?? "–").join(", ")}]` : v}`);
  return `${check.type}: ${parts.join(", ")}`;
}
