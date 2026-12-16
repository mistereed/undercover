import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";
import { signIn } from "./sign-in";

const ROUNDS = "/api/runs/rounds";

// Plays the agent's service up to a change waiting for a handler, through the
// operations it records a round with. Returns the round's id.
async function playToAWaitingChange(
  request: APIRequestContext,
): Promise<string> {
  const opened = await request.post(ROUNDS, {
    data: { thread_id: "round-e2e", handler_id: "HND-01" },
  });
  const { round_id } = (await opened.json()) as { round_id: number };
  const id = String(round_id);
  const current = await request.get("/api/configurations/current/agent");
  const { instructions } = (await current.json()) as { instructions: string };
  await request.post(`${ROUNDS}/${id}/proposal`, {
    data: {
      kind: "change",
      instructions: `${instructions}\nRefer a claim with no receipts.`,
      model: "openai/gpt-6-luna",
      reasoning_effort: "medium",
      reason: "It approves claims with documents missing.",
    },
  });
  return id;
}

test("a handler approves the improver's change, which reaches the agent's service with their id", async ({
  page,
  request,
}) => {
  const id = await playToAWaitingChange(request);
  await signIn(page);
  await page.getByRole("link", { name: "Improvement" }).click();
  await expect(page.getByRole("status")).toContainText(
    "The improver has proposed a change",
  );
  const change = page.getByRole("region", {
    name: "Change waiting for approval",
  });
  await expect(
    change.getByText("Refer a claim with no receipts."),
  ).toBeVisible();
  await expect(change.getByText("openai/gpt-6-luna, low effort")).toBeVisible();
  await expect(
    change.getByText("openai/gpt-6-luna, medium effort"),
  ).toBeVisible();

  await change.getByRole("button", { name: "Approve change" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Approve change" }).click();
  await expect(dialog).toBeHidden();
  const agent = await request.get("http://127.0.0.1:8003/calls");
  expect(await agent.json()).toContainEqual({
    path: `/rounds/${id}/decision`,
    body: { handler_id: "HND-01", approved: true, reason: "" },
  });

  // The stand-in only records the answer, so the test records it as the service would.
  await request.post(`${ROUNDS}/${id}/decisions`, {
    data: { handler_id: "HND-01", approved: true, reason: "" },
  });
  await expect(page.getByRole("status")).toContainText("Version 2 is approved");

  await page.getByRole("button", { name: "Stop round" }).click();
  await dialog.getByRole("button", { name: "Stop round" }).click();
  await expect(page.getByRole("status")).toContainText(
    "Dana Whitfield stopped it. Version 1 stays the current version.",
  );
  const rounds = page.getByRole("table", { name: "Rounds so far" });
  await expect(rounds.getByRole("link", { name: "Version 2" })).toBeVisible();
  const answers = page.getByRole("table", { name: "Approvals and rejections" });
  await expect(answers).toContainText("Dana Whitfield");
});
