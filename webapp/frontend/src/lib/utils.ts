import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import type { BuildError } from "./types";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function fmtNum(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return Number(value.toFixed(digits)).toString();
}

export function fmtSize(size: number[] | null | undefined, digits = 1): string {
  if (!size) return "–";
  return size.map((v) => v.toFixed(digits)).join(" × ") + " mm";
}

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} kB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
}

/** Copy text to the clipboard; falls back to a hidden textarea where the API is missing. */
export async function copyText(text: string): Promise<void> {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  document.execCommand("copy");
  area.remove();
}

/** One line for a build error: "project: Error: project.yaml: not valid YAML ...". */
export function buildErrorLine(err: BuildError | string | null | undefined): string {
  if (!err) return "";
  if (typeof err === "string") return err;
  return `${err.stage ? `${err.stage}: ` : ""}${err.type ? `${err.type}: ` : ""}${err.message ?? ""}`;
}

/** The full text of a build error: message, file:line, the code excerpt and the traceback. */
export function buildErrorText(err: BuildError | string | null | undefined): string {
  if (!err || typeof err === "string") return err ?? "";
  const parts = [buildErrorLine(err)];
  if (err.file) parts.push(`at ${err.file}${err.line ? `:${err.line}` : ""}`);
  if (err.excerpt?.trim()) parts.push(err.excerpt.trimEnd());
  if (err.traceback?.trim()) parts.push(err.traceback.trimEnd());
  return parts.join("\n\n");
}
