import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";
import { signIn } from "./sign-in";

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

// Evaluations work copies, so these tests leave the queue's claims alone.

async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  await request.post(`/api/claims/${claimId}/start`, {
    data: { thread_id: `${claimId}-e2e` },
  });
  await request.post(`/api/claims/${claimId}/decision`, {
    data: {
      decision,
      payout,
      reason: "As the policy says.",
      policy_section: "3. Trip Delay",
    },
  });
}

test("starting an evaluation on the dashboard reaches the agent's service with the set and N", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Scoreboard" }).click();
  await page.getByLabel("Set").selectOption("Held-out set");
  await page.getByLabel("Claims").selectOption("The tiny five");
  await page.getByLabel("Claim agents at once").fill("5");
  await page.getByRole("button", { name: "Start evaluation" }).click();
  await expect(async () => {
    const agent = await request.get("http://127.0.0.1:8003/calls");
    expect(await agent.json()).toContainEqual({
      path: "/evaluations",
      body: { eval_set: "held_out", tiny: true, n: 5 },
    });
  }).toPass();
});

test("an evaluation shows on the scoreboard with its measures and opens to its claims", async ({
  page,
  request,
}) => {
  const opened = await request.post("/api/runs/evaluations", {
    data: {
      n: 5,
      eval_set: "evaluation",
      tiny: true,
      round_id: null,
    },
  });
  const { run_id } = (await opened.json()) as { run_id: number };
  const id = String(run_id);
  await decide(request, `CLM-1007-E${id}`, "approve", 50);
  await decide(request, `CLM-1015-E${id}`, "approve", 1250);
  await request.post(`/api/runs/${id}/finish`);

  await page.goto("/#/scoreboard");
  const row = page
    .getByRole("table", { name: "Evaluations" })
    .getByRole("row", { name: new RegExp(`Evaluation ${id}\\b`) });
  // Right on CLM-1007 and on CLM-1017, undecided and so a referral, as the
  // handler's; $1,250 approved where the handler declined, and two needless
  // referrals at $50.
  await expect(row).toContainText("Evaluation set, tiny five");
  await expect(row).toContainText("Finished");
  await expect(row).toContainText("40%");
  await expect(row).toContainText("$1,350.00");
  // (1.9 + 0.2) / 5, with the three undecided at 0
  await expect(row).toContainText("0.42");

  await row.getByRole("link", { name: `Evaluation ${id}` }).click();
  const claims = page.getByRole("table", { name: "Claims in this evaluation" });
  await expect(claims.getByRole("row")).toHaveCount(6);
  const miss = claims.getByRole("row", { name: new RegExp(`CLM-1015-E${id}`) });
  await expect(miss).toContainText("Miss");
  await expect(miss).toContainText("Declined");
  await expect(miss).toContainText("Approved, $1,250.00");

  // The judge's stand-in gives a B for the handler's decision, and an F otherwise.
  const hit = claims.getByRole("row", { name: new RegExp(`CLM-1007-E${id}`) });
  await expect(hit).toContainText("B 1.90");
  await expect(hit).toContainText("YesNo");
  await expect(miss).toContainText("F 0.20");
  await expect(page.getByText("Judge's cost")).toBeVisible();
  await expect(page.getByText("$0.0008")).toBeVisible();

  await miss.getByRole("link", { name: `CLM-1015-E${id}` }).click();
  await expect(page.getByText(/This is a copy of a claim in/)).toBeVisible();
  await expect(page.locator(".state").first()).toHaveText(
    "Waiting for sign-off",
  );
  await expect(page.getByText("Sign-off needed")).toBeHidden();
});
