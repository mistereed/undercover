import { vi } from "vitest";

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

export const HANDLERS = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    can_approve_over_limit: true,
  },
  {
    handler_id: "HND-02",
    name: "Marcus Oyelaran",
    role: "Claims Handler",
    can_approve_over_limit: false,
  },
];

export function claimDetail(overrides: Record<string, unknown> = {}) {
  return {
    claim_id: "CLM-1003",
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
