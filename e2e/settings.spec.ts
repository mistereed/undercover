import { expect, test } from "@playwright/test";
import { signIn } from "./sign-in";

test("Dana Whitfield changes the spending limit, and it's still there after a reload", async ({
  page,
}) => {
  await signIn(page);
  await page.getByRole("link", { name: "Settings" }).click();
  const limit = page.getByLabel("Spending limit for each round");
  await expect(limit).toHaveValue("0.50");
  await limit.fill("0.75");
  await page.getByRole("button", { name: "Save changes" }).click();
  await page.getByRole("button", { name: "Change settings" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.reload();
  await expect(limit).toHaveValue("0.75");
  await expect(
    page
      .getByRole("table", { name: "Changes to the settings" })
      .getByRole("row", { name: /Spending limit.*\$0\.50.*\$0\.75/ }),
  ).toContainText("Dana Whitfield");
});

test("Marcus Oyelaran can't change a setting, on the page or past it", async ({
  page,
}) => {
  await signIn(page, "Marcus Oyelaran");
  await page.goto("/#/settings");
  await expect(
    page.getByText(/You can see the settings but not change them/),
  ).toBeVisible();
  await expect(page.getByLabel("Approval limit")).toBeDisabled();
});

test("the appearance switches to dark and back, over a reload", async ({
  page,
}) => {
  await signIn(page);
  await page.goto("/#/settings");
  const root = page.locator("html");
  await page.getByRole("radio", { name: "Dark" }).check();
  await expect(root).toHaveCSS("background-color", "rgb(4, 35, 46)");
  await page.reload();
  await expect(root).toHaveCSS("background-color", "rgb(4, 35, 46)");
  await page.getByRole("radio", { name: "Light" }).check();
  await expect(root).toHaveCSS("background-color", "rgb(240, 244, 245)");
});
