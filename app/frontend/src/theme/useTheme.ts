import { useSyncExternalStore } from "react";

/** Appearance choice (ADR 0023): follow the system, or force light or dark. Stored per user. */
export type ThemeChoice = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

const STORAGE_KEY = "mpp-theme";
const LEGACY_KEY = "portfolio-theme";
const THEME_COLORS: Record<ResolvedTheme, string> = { light: "#eef3f6", dark: "#071520" };
const darkQuery = typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
const listeners = new Set<() => void>();

function isChoice(value: unknown): value is ThemeChoice {
  return value === "system" || value === "light" || value === "dark";
}

function readStored(): ThemeChoice {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (isChoice(stored)) return stored;
    const legacy = localStorage.getItem(LEGACY_KEY);
    return legacy === "dark" || legacy === "light" ? legacy : "system";
  } catch {
    return "system";
  }
}

let choice: ThemeChoice = readStored();

export function resolveTheme(value: ThemeChoice): ResolvedTheme {
  if (value !== "system") return value;
  return darkQuery?.matches ? "dark" : "light";
}

function apply() {
  const resolved = resolveTheme(choice);
  document.documentElement.dataset.theme = resolved;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", THEME_COLORS[resolved]);
  listeners.forEach((listener) => listener());
}

darkQuery?.addEventListener("change", () => {
  if (choice === "system") apply();
});
apply();

function store(value: ThemeChoice) {
  choice = value;
  try {
    localStorage.setItem(STORAGE_KEY, value);
    localStorage.removeItem(LEGACY_KEY);
  } catch {
    // Storage can be unavailable (private mode); the theme still applies for this visit.
  }
  apply();
}

/** The user picked a theme: apply it, remember it here and save it on their account. */
export function chooseTheme(value: ThemeChoice) {
  store(value);
  void fetch("/api/auth/me", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ theme: value }),
  }).catch(() => undefined); // offline or signed out: the local choice still holds
}

/** The account's saved theme, read after login: apply it without saving it back. */
export function adoptAccountTheme(value: unknown) {
  if (isChoice(value) && value !== choice) store(value);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTheme(): { choice: ThemeChoice; resolved: ResolvedTheme; choose: (value: ThemeChoice) => void } {
  const current = useSyncExternalStore(subscribe, () => `${choice}:${resolveTheme(choice)}`);
  const [currentChoice, resolved] = current.split(":") as [ThemeChoice, ResolvedTheme];
  return { choice: currentChoice, resolved, choose: chooseTheme };
}
