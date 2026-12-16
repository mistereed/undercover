import type { Settings } from "./api";
import { money } from "./format";

// Shares are kept as fractions and shown as percentages.
type Unit = "dollars" | "percent" | "grade" | "agents";

export interface Field {
  name: string;
  label: string;
  unit: Unit;
  min: number;
  max: number;
  step: number;
}

function margins(kind: "noise" | "tolerance", label: string): Field[] {
  const name = (measure: string) => `${kind}.${measure}`;
  const percent = { unit: "percent" as const, min: 0, step: 1 };
  return [
    {
      name: name("accuracy"),
      label: `Accuracy ${label}`,
      ...percent,
      max: 100,
    },
    {
      name: name("grade"),
      label: `Grade ${label}`,
      unit: "grade",
      min: 0,
      max: 3,
      step: 0.01,
    },
    {
      name: name("cost_per_claim"),
      label: `Cost per claim ${label}`,
      ...percent,
      max: 1000,
    },
    {
      name: name("seconds_per_claim"),
      label: `Time per claim ${label}`,
      ...percent,
      max: 1000,
    },
  ];
}

export const APPROVAL_LIMIT: Field = {
  name: "approval_limit",
  label: "Approval limit",
  unit: "dollars",
  min: 0,
  max: 100_000,
  step: 0.01,
};

export const OBJECTIVES: Field[] = [
  {
    name: "objectives.accuracy",
    label: "Lowest accuracy",
    unit: "percent",
    min: 0,
    max: 100,
    step: 1,
  },
  {
    name: "objectives.grade",
    label: "Lowest grade",
    unit: "grade",
    min: 0,
    max: 3,
    step: 0.01,
  },
];

export const NOISE = margins("noise", "noise");
export const TOLERANCE = margins("tolerance", "tolerance");

export const ROUNDS: Field[] = [
  {
    name: "spending_limit",
    label: "Spending limit for each round",
    unit: "dollars",
    min: 0.01,
    max: 100,
    step: 0.01,
  },
  {
    name: "agents_at_once",
    label: "Claim agents at once",
    unit: "agents",
    min: 1,
    max: 25,
    step: 1,
  },
];

export const FIELDS = [
  APPROVAL_LIMIT,
  ...OBJECTIVES,
  ...NOISE,
  ...TOLERANCE,
  ...ROUNDS,
];

export const UNIT_LABELS: Record<Unit, string> = {
  dollars: "US dollars",
  percent: "%",
  grade: "out of 3",
  agents: "agents",
};

export type Values = Record<string, number>;

export function valuesOf(settings: Settings): Values {
  const values: Values = {};
  for (const [name, value] of Object.entries(settings)) {
    if (typeof value === "number") values[name] = value;
    else
      for (const [measure, amount] of Object.entries(
        value as Record<string, number>,
      ))
        values[`${name}.${measure}`] = amount;
  }
  return values;
}

export function settingsFrom(values: Values): Record<string, unknown> {
  const settings: Record<string, number | Values> = {};
  for (const [name, value] of Object.entries(values)) {
    const [group, measure] = name.split(".");
    if (group === name) settings[name] = value;
    else settings[group] = { ...(settings[group] as Values), [measure]: value };
  }
  return settings;
}

const SCALE = 100;

// A setting's number as it's typed in its field, and back.
export function typed(field: Field, value: number): number {
  return field.unit === "percent" ? Number((value * SCALE).toFixed(2)) : value;
}

// The value as its box shows it.
export function boxed(field: Field, value: number): string {
  return field.unit === "dollars"
    ? value.toFixed(2)
    : String(typed(field, value));
}

export function untyped(field: Field, value: number): number {
  return field.unit === "percent" ? value / SCALE : value;
}

export function shown(field: Field, value: number): string {
  switch (field.unit) {
    case "dollars":
      return money(value);
    case "percent":
      return `${String(typed(field, value))}%`;
    case "grade":
      return value.toFixed(2);
    case "agents":
      return String(value);
  }
}
