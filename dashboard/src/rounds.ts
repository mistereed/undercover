import type { Round, Stage } from "./api";
import type { Tone } from "./StatusBadge";

export const CLOSED: Stage[] = ["finished", "stopped"];

export const STAGES: Record<Stage, { tone: Tone; label: string }> = {
  first_evaluations: { tone: "sand", label: "First evaluations" },
  improver_working: { tone: "sand", label: "Improver working" },
  change_waiting: { tone: "terracotta", label: "Waiting for approval" },
  evaluations: { tone: "sand", label: "Evaluating" },
  verdict: { tone: "teal", label: "Verdict in" },
  recipe_waiting: { tone: "terracotta", label: "Waiting for approval" },
  finished: { tone: "slate", label: "Finished" },
  stopped: { tone: "crimson", label: "Stopped" },
};

export const STEPS = [
  "First evaluations",
  "Improver working",
  "Change approval",
  "Evaluations",
  "Verdict",
  "Recipe approval",
  "Finished",
];

const STEP_OF: Record<Stage, number> = {
  first_evaluations: 0,
  improver_working: 1,
  change_waiting: 2,
  evaluations: 3,
  verdict: 4,
  recipe_waiting: 5,
  finished: 6,
  stopped: 6,
};

// The step a round is on. The improver also works between the later steps: after an
// approval it moves on to the evaluations, and after the verdict to the recipe.
export function stepOf(round: Round): number {
  if (round.stage !== "improver_working" || round.version === null)
    return STEP_OF[round.stage];
  return round.kept === null ? STEP_OF.evaluations : STEP_OF.verdict;
}

function sentence(text: string): string {
  return text.endsWith(".") ? text : `${text}.`;
}

function verdictOf(round: Round): string {
  const version = `Version ${String(round.version)}`;
  const given = round.kept ? "was kept" : "was rolled back";
  return `${version} ${given}. ${round.why ?? ""}.`;
}

function triedSoFar(round: Round): string {
  return round.kept === null ? "" : `${verdictOf(round)} `;
}

function whatStands(round: Round): string {
  return round.kept === null
    ? `Version ${String(round.base_version)} stays the current version.`
    : verdictOf(round);
}

function workingOn(round: Round): string {
  if (round.version === null)
    return "The improver is reading the results and preparing a change.";
  if (round.kept === null)
    return `Version ${String(round.version)} is approved. The improver is about to evaluate it.`;
  return `${verdictOf(round)} The improver is finishing the round.`;
}

// Where a round has got to, in a sentence.
export function progressOf(round: Round): string {
  const number = String(round.progress);
  switch (round.stage) {
    case "first_evaluations":
      return `Running the current version's first evaluations: ${number} of 3.`;
    case "improver_working":
      return workingOn(round);
    case "change_waiting":
      return "The improver has proposed a change. Read it below, then approve or reject it.";
    case "evaluations":
      return `Evaluating version ${String(round.version)}: ${number} of 3.`;
    case "verdict":
      return `${verdictOf(round)} The improver is working on its recipe.`;
    case "recipe_waiting":
      return `${triedSoFar(round)}The improver has proposed a new recipe. Read it below, then approve or reject it.`;
    case "finished":
      return round.kept === null
        ? "The round finished with no version tried."
        : verdictOf(round);
    case "stopped":
      return `${sentence(round.note ?? "The round was stopped")} ${whatStands(round)}`;
  }
}
