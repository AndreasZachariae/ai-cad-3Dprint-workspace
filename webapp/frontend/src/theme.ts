// Colour theme: follow the system, or force light or dark (kept in localStorage).
// The resolved theme is the `dark` class on <html>; index.html sets it before the first
// paint with the same rule, so the page does not flash light.
import { useSyncExternalStore } from "react";

export type ThemeChoice = "system" | "light" | "dark";
export type Theme = "light" | "dark";

const KEY = "cad.theme";
const media = window.matchMedia("(prefers-color-scheme: dark)");

function load(): ThemeChoice {
  const v = localStorage.getItem(KEY);
  return v === "light" || v === "dark" ? v : "system";
}

let choice: ThemeChoice = load();
const listeners = new Set<() => void>();

function resolved(): Theme {
  return choice === "system" ? (media.matches ? "dark" : "light") : choice;
}

function apply(): void {
  const t = resolved();
  document.documentElement.classList.toggle("dark", t === "dark");
  document.documentElement.style.colorScheme = t;
  for (const l of listeners) l();
}

media.addEventListener("change", () => {
  if (choice === "system") apply();
});
apply();

export function setTheme(next: ThemeChoice): void {
  choice = next;
  if (next === "system") localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, next);
  apply();
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => listeners.delete(l);
};

/** The owner's choice and the theme it resolves to. */
export function useTheme(): { choice: ThemeChoice; theme: Theme; set: (c: ThemeChoice) => void } {
  const c = useSyncExternalStore(subscribe, () => choice);
  const theme = useSyncExternalStore(subscribe, resolved);
  return { choice: c, theme, set: setTheme };
}
