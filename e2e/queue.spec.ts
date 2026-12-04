import { expect, test } from "@playwright/test";

test("the queue shows every claim waiting", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "UnderCover" })).toBeVisible();
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(25);
  await expect(rows.first()).toContainText("CLM-1001");
  await expect(rows.first()).toContainText("Maya Patel");
  await expect(rows.first()).toContainText("$420.00");
  await expect(page.getByText("Waiting", { exact: true })).toHaveCount(25);
});

test("the queue updates without a reload", async ({ page, request }) => {
  await page.goto("/");
  const row = page.locator("tr", { hasText: "CLM-1025" });
  await expect(row).toContainText("Waiting");
  await request.post("/api/claims/CLM-1025/start");
  await expect(row).toContainText("In progress");
});
