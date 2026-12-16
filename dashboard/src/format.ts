import type { EvalSet, Run, RunStatus, Status } from "./api";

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
  minimumFractionDigits: 2,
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

export function percent(share: number): string {
  return `${String(Math.round(share * 100))}%`;
}

export function reasonFor(error: unknown, otherwise: string): string {
  return error instanceof Error ? error.message : otherwise;
}
