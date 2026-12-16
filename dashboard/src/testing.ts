import { render } from "@testing-library/react";
import { createElement } from "react";
import type { ReactNode } from "react";
import { vi } from "vitest";
import type { Handler, SettingsInForce } from "./api";
import { HandlerContext } from "./handler";

export function stubApi(routes: Record<string, unknown>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const key = init?.method === "POST" ? `POST ${url}` : url;
    if (!(key in routes))
      return Promise.resolve(new Response("", { status: 404 }));
    const reply = routes[key];
    if (reply instanceof Response) return Promise.resolve(reply.clone());
    return Promise.resolve(new Response(JSON.stringify(reply)));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

export const CLAIMS = [
  {
    claim_id: "CLM-1001",
    customer_name: "Maya Patel",
    claim_type: "trip_delay",
    submitted_on: "2026-06-24",
    amount_claimed: 420,
    status: "decided",
    decision: "approve",
    payout: 420,
  },
  {
    claim_id: "CLM-1002",
    customer_name: "Omar Haddad",
    claim_type: "emergency_medical",
    submitted_on: "2026-07-02",
    amount_claimed: 1250,
    status: "waiting",
    decision: null,
    payout: null,
  },
];

export const DANA: Handler = {
  handler_id: "HND-01",
  name: "Dana Whitfield",
  role: "Senior Claims Handler",
  can_approve_over_limit: true,
};

export const MARCUS: Handler = {
  handler_id: "HND-02",
  name: "Marcus Oyelaran",
  role: "Claims Handler",
  can_approve_over_limit: false,
};

// Renders a page as a signed-in handler sees it.
export function renderAs(handler: Handler, page: ReactNode) {
  return render(createElement(HandlerContext, { value: handler }, page));
}

export function claimDetail(overrides: Record<string, unknown> = {}) {
  return {
    claim_id: "CLM-1003",
    evaluation_id: null,
    status: "waiting",
    thread_id: null,
    sign_off: null,
    claim: {
      claim_id: "CLM-1003",
      claim_type: "emergency_medical",
      submitted_on: "2026-07-06",
      incident_date: "2026-07-01",
      incident_location: "Kyoto, Japan",
      summary: "Broken wrist on a temple stair",
      story: "I slipped on a wet stair and broke my wrist.",
      items: [
        {
          description: "Hospital treatment",
          category: "medical",
          amount: 3800,
        },
      ],
      amount_claimed: 3800,
      documents: [
        {
          name: "Hospital invoice",
          type: "invoice",
          content: "Total: $3,800.00.",
        },
      ],
    },
    policy: {
      policy_id: "POL-2003",
      plan: "premium",
      add_ons: ["adventure_sports"],
      purchased_on: "2026-05-01",
      trip: {
        destination: "Kyoto, Japan",
        departs_on: "2026-06-28",
        returns_on: "2026-07-10",
        trip_cost: 4200,
      },
      travelers: ["Aiko Tanaka"],
    },
    customer: {
      customer_id: "CUS-3003",
      name: "Aiko Tanaka",
      customer_since: "2024-01-15",
      previous_claims: [],
    },
    decision: null,
    steps: [],
    payment: null,
    ...overrides,
  };
}

export const OVER_LIMIT_DECISION = {
  decision: "approve",
  payout: 3750,
  reason: "Treatment is covered, less the $50 deductible.",
  policy_section: "7. Emergency Medical",
  approval_limit: 1000,
  decided_at: null,
};

export function dispatchDetail(overrides: Record<string, unknown> = {}) {
  return {
    run: {
      run_id: 7,
      kind: "dispatch",
      n: 3,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      eval_set: null,
      tiny: null,
      status: "running",
      started_at: "2026-12-15T15:00:00+00:00",
      finished_at: null,
      claim_ids: ["CLM-1001", "CLM-1002", "CLM-1004"],
    },
    claims: [
      {
        claim_id: "CLM-1001",
        customer_name: "Maya Patel",
        status: "decided",
        decision: "approve",
        payout: 420,
      },
      {
        claim_id: "CLM-1002",
        customer_name: "Tom Becker",
        status: "awaiting_sign_off",
        decision: "approve",
        payout: 1250,
      },
      {
        claim_id: "CLM-1004",
        customer_name: "Lena Fischer",
        status: "in_progress",
        decision: null,
        payout: null,
      },
    ],
    summary: {
      approved: 2,
      declined: 0,
      referred: 0,
      awaiting_sign_off: [{ claim_id: "CLM-1002", payout: 1250 }],
      left_for_handler: [],
      unfinished: ["CLM-1004"],
    },
    model_cost: 0.0423,
    seconds: 83,
    ...overrides,
  };
}

export const MEASURES = {
  decision_accuracy: 0.8,
  accuracy: 0.6,
  cost_of_mistakes: 1550,
  straight_through: 0.9,
  model_cost_per_claim: 0.0123,
  seconds_per_claim: 41,
  seconds: 95,
};

export function evaluationRun(overrides: Record<string, unknown> = {}) {
  return {
    run_id: 4,
    kind: "evaluation",
    n: 5,
    model: "openai/gpt-6-luna",
    reasoning_effort: "low",
    eval_set: "evaluation",
    tiny: true,
    status: "finished",
    started_at: "2026-12-15T15:00:00+00:00",
    finished_at: "2026-12-15T15:01:35+00:00",
    claim_ids: ["CLM-1007-E4", "CLM-1015-E4"],
    ...overrides,
  };
}

export function evaluationDetail() {
  return {
    run: evaluationRun(),
    measures: MEASURES,
    model_cost: 0.0246,
    claims: [
      {
        claim_id: "CLM-1007-E4",
        source_claim_id: "CLM-1007",
        customer_name: "Maya Patel",
        status: "decided",
        decision: "approve",
        payout: 50,
        reason: "Covered.",
        handler_decision: "approve",
        handler_payout: 50,
        right: true,
        mistake_cost: 0,
        model_cost: 0.0121,
        seconds: 40,
      },
      {
        claim_id: "CLM-1015-E4",
        source_claim_id: "CLM-1015",
        customer_name: "Omar Haddad",
        status: "in_progress",
        decision: null,
        payout: null,
        reason: null,
        handler_decision: "decline",
        handler_payout: 0,
        right: false,
        mistake_cost: 50,
        model_cost: 0.0125,
        seconds: 42,
      },
    ],
  };
}

export function settingsInForce(
  overrides: Partial<SettingsInForce> = {},
): SettingsInForce {
  const noise = {
    accuracy: 0.1,
    grade: 0.15,
    cost_per_claim: 0.15,
    seconds_per_claim: 0.15,
  };
  return {
    settings: {
      approval_limit: 1000,
      objectives: { accuracy: 0.6, grade: 1 },
      noise,
      tolerance: { ...noise, cost_per_claim: 1, seconds_per_claim: 0.25 },
      spending_limit: 0.5,
      agents_at_once: 25,
    },
    changes: [
      {
        setting: "approval_limit",
        old: 750,
        new: 1000,
        changed_by: "Dana Whitfield",
        changed_at: "2026-12-16T15:00:00+00:00",
      },
    ],
    models_allowed: [
      {
        model: "openai/gpt-6-luna",
        reasoning_efforts: ["none", "low", "medium"],
        input_price: 0.1,
        output_price: 0.5,
      },
    ],
    ...overrides,
  };
}
