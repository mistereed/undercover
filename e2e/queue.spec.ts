import { expect, test } from "@playwright/test";

// The tests share one database, so each changes only its own claims:
// CLM-1025 here, CLM-1010 in claim.spec.ts.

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
  await request.post("/api/claims/CLM-1025/start");
  await expect(row).toContainText("In progress");
});
