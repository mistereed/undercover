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

export async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${String(response.status)}`);
  return (await response.json()) as T;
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

export interface AgentInstructions {
  queue: string;
  claim: string;
}

export type TodoStatus = "to_do" | "in_progress" | "done" | "left_for_handler";

export interface TodoItem {
  text: string;
  status: TodoStatus;
}

export interface Run {
  run_id: number;
  cap: number;
  todos: TodoItem[];
  summary: string | null;
  started_at: string;
  finished_at: string | null;
}

export async function postJson<T>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = (await response.json()) as T & { detail?: string };
  if (!response.ok) throw new Error(data.detail ?? String(response.status));
  return data;
}
