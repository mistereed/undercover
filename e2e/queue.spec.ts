import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

// The tests share one database, so each changes only its own claims or copies:
// CLM-1024 and CLM-1025 here, CLM-1010 in claim.spec.ts.

test("the queue lists every claim in order", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "UnderCover" })).toBeVisible();
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(25);
  await expect(rows.first()).toContainText("CLM-1001");
  await expect(rows.first()).toContainText("Maya Patel");
  await expect(rows.first()).toContainText("$420.00");
  await expect(rows.first()).toContainText("Waiting");
  await expect(rows.last()).toContainText("CLM-1025");
});

test("the queue updates without a reload", async ({ page, request }) => {
  await page.goto("/");
  const row = page.locator("tr", { hasText: "CLM-1025" });
  await expect(row).toContainText("Waiting");
  await request.post("/api/claims/CLM-1025/start", {
    data: { thread_id: "e2e" },
  });
  await expect(row).toContainText("In progress");
});

test("the queue page shows the latest dispatch and its summary", async ({
  page,
  request,
}) => {
  const opened = await request.post("/api/runs/dispatches", {
    data: {
      n: 2,
      model: "openai/gpt-6-luna",
      reasoning_effort: "low",
      claim_ids: ["CLM-1024", "CLM-1025"],
    },
  });
  const { run_id } = (await opened.json()) as { run_id: number };
  await page.goto("/");
  const panel = page.locator("section", {
    has: page.getByRole("heading", { name: "The latest dispatch" }),
  });
  await expect(panel).toContainText("up to 2 claim agents at once");
  const rows = panel.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(1)).toContainText("CLM-1024");
  await expect(rows.nth(2)).toContainText("CLM-1025");
  await request.post("/api/claims/CLM-1024/start", {
    data: { thread_id: "e2e" },
  });
  await expect(rows.nth(1)).toContainText("In progress");
  await request.post(`/api/runs/${String(run_id)}/finish`);
  await expect(panel).toContainText("0 approved, 0 declined, 0 referred.");
  await expect(panel).toContainText(
    "CLM-1024 is still in progress for the next dispatch.",
  );
});

test("starting a dispatch on the dashboard reaches the agent's service with N", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByLabel("Claim agents at once").fill("7");
  await page.getByRole("button", { name: "Start dispatch" }).click();
  // The backend is set to the stand-in on port 8003, not the service on 8002.
  await expect(async () => {
    const agent = await request.get("http://127.0.0.1:8003/calls");
    expect(await agent.json()).toContainEqual({
      path: "/dispatches",
      body: { n: 7 },
    });
  }).toPass();
});

test("a claim that fails twice is left for a handler", async ({
  page,
  request,
}) => {
  for (const reason of ["The model timed out.", "The provider failed."]) {
    await request.post("/api/claims/CLM-1024/start", {
      data: { thread_id: "e2e" },
    });
    await request.post("/api/claims/CLM-1024/release", { data: { reason } });
  }
  await page.goto("/");
  const queue = page.locator("section", {
    has: page.getByRole("heading", { name: "Claims queue" }),
  });
  const row = queue.locator("tr", { hasText: "CLM-1024" });
  await expect(row.locator(".state")).toHaveText("Left for a handler");
  await expect(row.locator(".state")).toHaveCSS(
    "background-color",
    "rgb(193, 18, 31)",
  );
  await row.getByRole("link", { name: "CLM-1024" }).click();
  await expect(page.locator(".claim-title .state")).toHaveText(
    "Left for a handler",
  );
  await expect(
    page.getByText(/Left for a handler after 2 tries/),
  ).toBeVisible();
});
