import { expect } from "@playwright/test";
import type { Page } from "@playwright/test";

// Signs in through the sign-in page, as a handler would.
export async function signIn(page: Page, name = "Dana Whitfield") {
  await page.goto("/");
  const email = `${name.toLowerCase().replace(" ", ".")}@undercover.example`;
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator(".signed-in")).toContainText(name);
}
