import type { ReactNode } from "react";

export type Tone = "teal" | "sand" | "terracotta" | "slate" | "crimson";

// A status of our own, such as a claim's state, whose color is set in styles.css.
type Status = `state-${string}` | `run-${string}` | "miss-label";

// A status, always as a color and a word.
export function StatusBadge({
  tone,
  children,
}: Readonly<{ tone: Tone | Status; children: ReactNode }>) {
  const color = tone.includes("-") ? tone : `tone-${tone}`;
  return <span className={`state ${color}`}>{children}</span>;
}
