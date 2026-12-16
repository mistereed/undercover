import type { EvalSet, Run, RunStatus, Status, Version } from "./api";
import type { Tone } from "./StatusBadge";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const day = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function money(amount: number): string {
  return dollars.format(amount);
}

export function date(isoDate: string): string {
  return day.format(new Date(isoDate));
}

export function words(code: string): string {
  const text = code.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  awaiting_sign_off: "Waiting for sign-off",
  decided: "Decided",
  needs_handler: "Left for a handler",
};

export const RUN_LABELS: Record<RunStatus, string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

const fineDollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 4,
  maximumFractionDigits: 4,
});

export function cost(amount: number): string {
  return fineDollars.format(amount);
}

export function duration(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return minutes
    ? `${String(minutes)} min ${String(rest)} s`
    : `${String(rest)} s`;
}

const DECISION_LABELS: Record<string, string> = {
  approve: "Approved",
  decline: "Declined",
  refer: "Referred",
};

export function decisionLabel(decision: string): string {
  return DECISION_LABELS[decision] ?? words(decision);
}

const moment = new Intl.DateTimeFormat("en-US", {
  dateStyle: "medium",
  timeStyle: "short",
});

const clock = new Intl.DateTimeFormat("en-US", { timeStyle: "medium" });

export function dateTime(isoTime: string): string {
  return moment.format(new Date(isoTime));
}

export function time(isoTime: string): string {
  return clock.format(new Date(isoTime));
}

export const EVAL_SET_LABELS: Record<EvalSet, string> = {
  evaluation: "Evaluation set",
  held_out: "Held-out set",
};

export function setLabel(run: Run): string {
  const set = run.eval_set ? EVAL_SET_LABELS[run.eval_set] : "";
  return run.tiny ? `${set}, tiny five` : set;
}

export const VERSION_STATES: Record<
  Version["state"],
  { tone: Tone; label: string }
> = {
  current: { tone: "teal", label: "Current" },
  kept: { tone: "slate", label: "Kept, then replaced" },
  rolled_back: { tone: "crimson", label: "Rolled back" },
  under_test: { tone: "sand", label: "Being tested" },
};

export function modelLabel(
  from: Pick<Version, "model" | "reasoning_effort">,
): string {
  return `${from.model}, ${from.reasoning_effort} effort`;
}

export function grade(score: number | null): string {
  return score === null ? "Not graded" : score.toFixed(2);
}

// The judge's check on an explanation, kept as how likely it is to be true.
export function yesOrNo(likelihood: number | null): string {
  if (likelihood === null) return "–";
  return likelihood >= 0.5 ? "Yes" : "No";
}

export function percent(share: number): string {
  return `${String(Math.round(share * 100))}%`;
}

export function reasonFor(error: unknown, otherwise: string): string {
  return error instanceof Error ? error.message : otherwise;
}
