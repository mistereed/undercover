import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConfigurationPage, VersionPage } from "./ConfigurationPage";
import {
  DANA,
  renderAs,
  stubApi,
  VERSION_1,
  VERSION_2,
  VERSION_2_DETAIL,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the current version, and every version with its held-out scores", async () => {
  stubApi({ "/api/configurations": [VERSION_2, VERSION_1] });
  renderAs(DANA, <ConfigurationPage />);
  expect(await screen.findByText("You work one claim.")).toBeDefined();
  const table = screen.getByRole("table", { name: "Versions" });
  const [, second, first] = within(table).getAllByRole("row");
  expect(within(second).getByText("Rolled back")).toBeDefined();
  expect(
    within(second).getByText("openai/gpt-6-luna, medium effort"),
  ).toBeDefined();
  expect(
    within(second)
      .getAllByRole("cell")
      .slice(4)
      .map((cell) => cell.textContent),
  ).toEqual(["2", "72%", "1.42", "$0.0012", "38 s"]);
  expect(within(first).getByText("Current")).toBeDefined();
  expect(within(first).getByText("No held-out runs yet")).toBeDefined();
});

it("shows a version's change in color, with the model before and after", async () => {
  stubApi({ "/api/configurations/2": VERSION_2_DETAIL });
  renderAs(DANA, <VersionPage version="2" />);
  const diff = await screen.findByRole("figure", {
    name: "Change to the instructions",
  });
  const lines = within(diff).getAllByRole("listitem");
  expect(lines.map((line) => line.className)).toEqual([
    "gap",
    "same",
    "removed",
    "added",
  ]);
  expect(lines[3].textContent).toContain("Refer a claim with no receipts.");
  expect(within(diff).getByText("1 added")).toBeDefined();
  expect(screen.getByText("openai/gpt-6-luna, low effort")).toBeDefined();
  expect(screen.getByText(/^Approved by Dana Whitfield/)).toBeDefined();
});

it("says there's nothing to compare the first version with", async () => {
  stubApi({
    "/api/configurations/1": { version: VERSION_1, before: null, changes: [] },
  });
  renderAs(DANA, <VersionPage version="1" />);
  expect(await screen.findByText(/This is the first version/)).toBeDefined();
});

it("says when a version can't be loaded, and when only the model changed", async () => {
  stubApi({ "/api/configurations/3": { ...VERSION_2_DETAIL, changes: [] } });
  renderAs(DANA, <VersionPage version="2" />);
  expect(
    await screen.findByText(/The backend isn't responding\./),
  ).toBeDefined();
  cleanup();
  renderAs(DANA, <VersionPage version="3" />);
  expect(
    await screen.findByText("The text is the same as before."),
  ).toBeDefined();
});
