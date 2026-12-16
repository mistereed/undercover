import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test("a wrong password shows why, and no page shows without a sign-in", async ({
  page,
}) => {
  await page.goto("/#/scoreboard");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await page
    .getByLabel("Email address")
    .fill("dana.whitfield@undercover.example");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toHaveText("Invalid login credentials");
});

test("a handler stays signed in over a reload, and signs out", async ({
  page,
}) => {
  await signIn(page, "Marcus Oyelaran");
  await page.reload();
  await expect(page.getByText("Marcus Oyelaran, Claims Handler")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("a handler action without a sign-in is refused", async ({ request }) => {
  const response = await request.post("/api/dispatches", { data: { n: 3 } });
  expect(response.status()).toBe(401);
});
