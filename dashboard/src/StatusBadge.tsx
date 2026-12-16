import type { ReactNode } from "react";

export type Tone = "teal" | "sand" | "terracotta" | "slate" | "crimson";

// A status, always as a color and a word.
export function StatusBadge({
  tone,
  children,
}: Readonly<{ tone: Tone; children: ReactNode }>) {
  return <span className={`state tone-${tone}`}>{children}</span>;
}
