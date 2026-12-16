import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ClaimPage } from "./ClaimPage";
import {
  claimDetail,
  DANA,
  MARCUS,
  OVER_LIMIT_DECISION,
  renderAs,
  stubApi,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const URL = "/api/claims/CLM-1003";

it("shows the claim in full before the agent works it", async () => {
  stubApi({ [URL]: claimDetail() });
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(
    await screen.findByText("Broken wrist on a temple stair"),
  ).toBeDefined();
  expect(screen.getByText("Waiting")).toBeDefined();
  expect(
    screen.getByText("I slipped on a wet stair and broke my wrist."),
  ).toBeDefined();
  expect(screen.getByText("Hospital invoice")).toBeDefined();
  expect(screen.getByText("Adventure sports")).toBeDefined();
  expect(screen.getByText(/None\. Customer since Jan 15, 2024/)).toBeDefined();
  expect(
    screen.getByText("The agent hasn't worked this claim yet."),
  ).toBeDefined();
  expect(screen.queryByText("The agent's decision")).toBeNull();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
});

it("shows the decision, the payment and the steps", async () => {
  stubApi({
    [URL]: claimDetail({
      status: "decided",
      decision: {
        ...OVER_LIMIT_DECISION,
        decided_at: "2026-12-04T20:36:35+00:00",
      },
      payment: {
        amount: 3750,
        signed_off_by: "Dana Whitfield",
        signed_off_at: "2026-12-04T21:00:00+00:00",
        paid_at: "2026-12-04T21:00:00+00:00",
      },
      steps: [
        {
          kind: "tool_call",
          text: 'get_claim {"claim_id": "CLM-1003"}',
          at: "2026-12-04T20:36:00+00:00",
        },
        { kind: "message", text: "Approved.", at: "2026-12-04T20:36:30+00:00" },
      ],
      customer: {
        customer_id: "CUS-3003",
        name: "Aiko Tanaka",
        customer_since: "2024-01-15",
        previous_claims: [
          {
            claim_id: "CLM-0400",
            filed_on: "2025-03-02",
            claim_type: "baggage",
            summary: "Lost suitcase",
            outcome: "approved",
            amount_paid: 300,
          },
        ],
      },
    }),
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(await screen.findByText("The agent's decision")).toBeDefined();
  expect(screen.getByText("Approved", { exact: true })).toBeDefined();
  expect(screen.getByText("7. Emergency Medical")).toBeDefined();
  expect(screen.getByText(OVER_LIMIT_DECISION.reason)).toBeDefined();
  expect(screen.getByText(/signed off by Dana Whitfield/)).toBeDefined();
  expect(screen.getByText('get_claim {"claim_id": "CLM-1003"}')).toBeDefined();
  expect(screen.getByText("Tool call")).toBeDefined();
  expect(screen.getByText(/Lost suitcase/)).toBeDefined();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
});

it("offers a sign-off when the payout is over the limit", async () => {
  stubApi({
    [URL]: claimDetail({
      status: "awaiting_sign_off",
      decision: OVER_LIMIT_DECISION,
    }),
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(await screen.findByText("Sign-off needed")).toBeDefined();
  expect(
    screen.getByRole("button", { name: "Sign off $3,750.00" }),
  ).toBeDefined();
});

it("says why a handler can't sign off over the limit, with no button", async () => {
  stubApi({
    [URL]: claimDetail({
      status: "awaiting_sign_off",
      decision: OVER_LIMIT_DECISION,
    }),
  });
  renderAs(MARCUS, <ClaimPage claimId="CLM-1003" />);
  expect(
    await screen.findByText(
      "You can't sign this off. Only a handler who can sign off payouts over the limit can.",
    ),
  ).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});

it("shows a sign-off waiting for the agent to pay", async () => {
  stubApi({
    [URL]: claimDetail({
      status: "in_progress",
      decision: OVER_LIMIT_DECISION,
      thread_id: "CLM-1003-1a2b3c4d",
      sign_off: {
        signed_off_by: "Dana Whitfield",
        signed_off_at: "2026-12-13T21:00:00+00:00",
      },
    }),
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(
    await screen.findByText(
      /Signed off by Dana Whitfield on .*\. Waiting for the agent to pay it\./,
    ),
  ).toBeDefined();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
  expect(screen.getByText("In progress")).toBeDefined();
});

it("says when the claim can't be loaded", async () => {
  stubApi({});
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(await screen.findByText("Couldn't load CLM-1003.")).toBeDefined();
});

it("has no sign-off form on an evaluation's copy", async () => {
  stubApi({
    [URL]: claimDetail({
      evaluation_id: 4,
      status: "awaiting_sign_off",
      decision: OVER_LIMIT_DECISION,
    }),
  });
  renderAs(DANA, <ClaimPage claimId="CLM-1003" />);
  expect(await screen.findByText(/This is a copy of a claim in/)).toBeDefined();
  expect(
    screen.getByRole("link", { name: "evaluation 4" }).getAttribute("href"),
  ).toBe("#/evaluations/4");
  expect(screen.getByText("The agent's decision")).toBeDefined();
  expect(screen.queryByText("Sign-off needed")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});
