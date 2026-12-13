import { expect, test } from "@playwright/test";

test("a claim opens from the queue", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "CLM-1002" }).click();
  await expect(page).toHaveURL(/#\/claims\/CLM-1002$/);
  await expect(page.getByRole("heading", { name: "CLM-1002" })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "The customer's story" }),
  ).toBeVisible();
  await expect(
    page.getByText("The agent hasn't worked this claim yet."),
  ).toBeVisible();
});

test("a handler's sign-off reaches the agent's service", async ({
  page,
  request,
}) => {
  await request.post("/api/claims/CLM-1010/start", {
    data: { thread_id: "e2e" },
  });
  await request.post("/api/claims/CLM-1010/decision", {
    data: {
      decision: "approve",
      payout: 1250,
      reason: "Treatment is covered.",
      policy_section: "7. Emergency Medical",
    },
  });
  const refused = await request.post("/api/claims/CLM-1010/payment", {
    data: { amount: 1250 },
  });
  expect(refused.status()).toBe(403);

  await page.goto("/#/claims/CLM-1010");
  await expect(page.locator(".state")).toHaveText("Waiting for sign-off");
  await page.getByRole("combobox").selectOption({ label: "Dana Whitfield" });
  await page.getByRole("button", { name: "Sign off $1,250.00" }).click();
  await expect(
    page.getByText(
      /Signed off by Dana Whitfield on .*\. Waiting for the agent to pay it\./,
    ),
  ).toBeVisible();
  await expect(page.locator(".state")).toHaveText("In progress");
  await expect(
    page.getByRole("heading", { name: "Sign-off needed" }),
  ).toBeHidden();

  const agent = await request.get("http://127.0.0.1:8003/calls");
  expect(await agent.json()).toEqual(["CLM-1010"]);
});

test("the instructions are read only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Agent instructions" }).click();
  await expect(
    page.getByRole("heading", { name: "Running the queue" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Working a claim" }),
  ).toBeVisible();
  await expect(page.getByText(/running the claims queue/)).toBeVisible();
  await expect(page.getByText(/working one claim/)).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});
