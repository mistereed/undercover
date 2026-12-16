import { accessToken } from "./auth";

export type Status =
  "waiting" | "in_progress" | "awaiting_sign_off" | "decided" | "needs_handler";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
  decision: string | null;
  payout: number | null;
}

// Sends the session's access token with every request, and throws the backend's
// reason when it refuses one.
async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const token = await accessToken();
  const response = await fetch(url, {
    ...init,
    headers: {
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
  if (!response.ok) {
    const { detail } = (await response.json().catch(() => ({}))) as {
      detail?: unknown;
    };
    throw new Error(
      typeof detail === "string"
        ? detail
        : `${url}: ${String(response.status)}`,
    );
  }
  return (await response.json()) as T;
}

export function getJson<T>(url: string): Promise<T> {
  return request<T>(url);
}

export function postJson<T>(url: string, body?: unknown): Promise<T> {
  return request<T>(url, { method: "POST", body: JSON.stringify(body) });
}

export interface ClaimItem {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface ClaimRecord {
  claim_id: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: ClaimItem[];
  amount_claimed: number;
  documents: ClaimDocument[];
}

export interface Policy {
  policy_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Customer {
  customer_id: string;
  name: string;
  customer_since: string;
  previous_claims: PreviousClaim[];
}

export interface Decision {
  decision: string;
  payout: number;
  reason: string;
  policy_section: string;
  approval_limit: number;
  decided_at: string | null;
}

export interface Step {
  kind: "message" | "tool_call" | "tool_result";
  text: string;
  at: string;
}

export interface Payment {
  amount: number;
  signed_off_by: string | null;
  signed_off_at: string | null;
  paid_at: string;
}

export interface SignOffRecord {
  signed_off_by: string;
  signed_off_at: string;
}

export interface ClaimDetail {
  claim_id: string;
  evaluation_id: number | null;
  status: Status;
  thread_id: string | null;
  sign_off: SignOffRecord | null;
  claim: ClaimRecord;
  policy: Policy;
  customer: Customer;
  decision: Decision | null;
  steps: Step[];
  payment: Payment | null;
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

export interface Objectives {
  accuracy: number;
  grade: number;
}

export interface Margins extends Objectives {
  cost_per_claim: number;
  seconds_per_claim: number;
}

export interface Settings {
  approval_limit: number;
  objectives: Objectives;
  noise: Margins;
  tolerance: Margins;
  spending_limit: number;
  agents_at_once: number;
}

export interface ModelAllowed {
  model: string;
  reasoning_efforts: string[];
  input_price: number;
  output_price: number;
}

export interface SettingChange {
  setting: string;
  old: number;
  new: number;
  changed_by: string;
  changed_at: string;
}

export interface SettingsInForce {
  settings: Settings;
  changes: SettingChange[];
  models_allowed: ModelAllowed[];
}

export interface Version {
  version: number;
  instructions: string;
  model: string;
  reasoning_effort: string;
  based_on: number | null;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  created_at: string;
  round_id: number | null;
  state: "current" | "kept" | "rolled_back" | "under_test";
}

export interface VersionScores {
  runs: number;
  decision_accuracy: number;
  accuracy: number;
  grade: number | null;
  cost_per_claim: number;
  seconds_per_claim: number;
}

export interface VersionSummary extends Version {
  held_out: VersionScores | null;
}

export interface DiffLine {
  kind: "added" | "removed" | "same" | "gap";
  text: string;
}

export interface VersionDetail {
  version: Version;
  before: Version | null;
  changes: DiffLine[];
}

export interface Recipe {
  version: number;
  recipe: string;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  created_at: string;
  round_id: number | null;
  changes: DiffLine[];
}

export type Stage =
  | "first_evaluations"
  | "improver_working"
  | "change_waiting"
  | "evaluations"
  | "verdict"
  | "recipe_waiting"
  | "finished"
  | "stopped";

export interface RoundDecision {
  kind: "change" | "recipe";
  proposal_reason: string;
  approved: boolean;
  reason: string;
  handler: string;
  at: string;
}

export interface RoundCost {
  improver: number;
  claim_agents: number;
  judge: number;
  total: number;
}

export interface Round {
  round_id: number;
  recipe_version: number;
  base_version: number;
  settings: Settings;
  stage: Stage;
  progress: number | null;
  version: number | null;
  model: string | null;
  reasoning_effort: string | null;
  version_reason: string | null;
  held_out_before: VersionScores | null;
  held_out_after: VersionScores | null;
  kept: boolean | null;
  why: string | null;
  note: string | null;
  started_by: string;
  started_at: string;
  finished_at: string | null;
  cost: RoundCost;
  decisions: RoundDecision[];
}

export interface Proposal {
  kind: "change" | "recipe";
  reason: string;
  base_version: number;
  model: string | null;
  reasoning_effort: string | null;
  model_before: string | null;
  reasoning_effort_before: string | null;
  changes: DiffLine[];
}

export interface RoundDetail extends Round {
  proposal: Proposal | null;
}

export type RunStatus = "running" | "finished" | "stopped";

export type EvalSet = "evaluation" | "held_out";

export interface Run {
  run_id: number;
  kind: "dispatch" | "evaluation";
  n: number;
  model: string;
  reasoning_effort: string;
  config_version: number;
  round_id: number | null;
  eval_set: EvalSet | null;
  tiny: boolean | null;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  claim_ids: string[];
}

export interface RunClaim {
  claim_id: string;
  customer_name: string;
  status: Status;
  decision: string | null;
  payout: number | null;
}

export interface HeldPayout {
  claim_id: string;
  payout: number;
}

export interface RunSummary {
  approved: number;
  declined: number;
  referred: number;
  awaiting_sign_off: HeldPayout[];
  left_for_handler: string[];
  unfinished: string[];
}

export interface DispatchDetail {
  run: Run;
  claims: RunClaim[];
  summary: RunSummary;
  model_cost: number;
  seconds: number;
}

export interface Measures {
  decision_accuracy: number;
  accuracy: number;
  cost_of_mistakes: number;
  straight_through: number;
  grade: number | null;
  model_cost_per_claim: number;
  seconds_per_claim: number;
  seconds: number;
}

export interface EvaluationClaim {
  claim_id: string;
  source_claim_id: string;
  customer_name: string;
  status: Status;
  decision: string | null;
  payout: number | null;
  reason: string | null;
  handler_decision: string;
  handler_payout: number;
  right: boolean;
  mistake_cost: number;
  letter: string | null;
  grade: number | null;
  same_grounds: number | null;
  same_section: number | null;
  model_cost: number;
  seconds: number;
}

export interface EvaluationSummary {
  run: Run;
  measures: Measures;
}

export interface EvaluationDetail extends EvaluationSummary {
  claims: EvaluationClaim[];
  model_cost: number;
  judge_cost: number;
}
