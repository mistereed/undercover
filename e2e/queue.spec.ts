import { expect, test } from "@playwright/test";

// The tests share one database, so each changes only its own claims:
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

test("the queue page shows the agent's run and its to-do list", async ({
  page,
  request,
}) => {
  const run = await request.post("/api/runs", { data: { cap: 2 } });
  const { run_id } = (await run.json()) as { run_id: number };
  await page.goto("/");
  const panel = page.locator("section", {
    has: page.getByRole("heading", { name: "The agent's run" }),
  });
  await expect(panel).toContainText("capped at 2 claims");
  await request.put(`/api/runs/${String(run_id)}/todos`, {
    data: {
      todos: [
        { text: "CLM-1024 trip delay", status: "done" },
        { text: "CLM-1025 baggage", status: "in_progress" },
      ],
    },
  });
  const items = panel.getByRole("listitem");
  await expect(items).toHaveCount(2);
  await expect(items.first()).toContainText("Done");
  await expect(items.last()).toContainText("In progress");
  await request.post(`/api/runs/${String(run_id)}/finish`, {
    data: { summary: "Worked 2 claims." },
  });
  await expect(panel).toContainText("Worked 2 claims.");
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
  const row = page.locator("tr", { hasText: "CLM-1024" });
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
