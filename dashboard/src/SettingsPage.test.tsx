import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SettingsPage } from "./SettingsPage";
import { DANA, MARCUS, renderAs, settingsInForce, stubApi } from "./testing";
import { savedTheme } from "./theme";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

function input(label: string) {
  return screen.getByLabelText<HTMLInputElement>(new RegExp(`^${label}`));
}

it("shows every setting with who last changed it, and the models allowed", async () => {
  stubApi({ "/api/settings": settingsInForce() });
  renderAs(DANA, <SettingsPage />);
  await screen.findByText("Approval limit", { selector: "h3" });
  const values = {
    "Approval limit": "1000.00",
    "Lowest accuracy": "60",
    "Lowest grade": "1",
    "Accuracy noise": "10",
    "Grade noise": "0.15",
    "Cost per claim noise": "15",
    "Time per claim noise": "15",
    "Accuracy tolerance": "10",
    "Grade tolerance": "0.15",
    "Cost per claim tolerance": "100",
    "Time per claim tolerance": "25",
    "Spending limit for each round": "0.50",
    "Claim agents at once": "25",
  };
  const shown = Object.keys(values).map((label) => [label, input(label).value]);
  expect(Object.fromEntries(shown)).toEqual(values);
  expect(screen.getByText(/^Dana Whitfield, Dec 16, 2026/)).toBeDefined();
  expect(screen.getAllByText("Starting value")).toHaveLength(12);
  const changes = screen.getByRole("table", {
    name: "Changes to the settings",
  });
  expect(within(changes).getByText("$750.00")).toBeDefined();
  const models = screen.getByRole("table", { name: "Models allowed" });
  expect(within(models).getByText("None, Low, Medium")).toBeDefined();
  expect(within(models).getByText("$0.10")).toBeDefined();
  expect(within(models).getByText("$0.50")).toBeDefined();
});

it("saves a senior handler's change after the dashboard's confirmation", async () => {
  const fetchMock = stubApi({
    "/api/settings": settingsInForce({ changes: [] }),
    "POST /api/settings": settingsInForce().settings,
  });
  renderAs(DANA, <SettingsPage />);
  const save = await screen.findByRole<HTMLButtonElement>("button", {
    name: "Save changes",
  });
  expect(save.disabled).toBe(true);
  fireEvent.change(input("Lowest accuracy"), { target: { value: "70" } });
  fireEvent.change(input("Spending limit"), { target: { value: "0.75" } });
  fireEvent.click(save);
  const dialog = await screen.findByRole("dialog", {
    name: "Change the settings?",
  });
  expect(within(dialog).getByText("Lowest accuracy: 60% to 70%")).toBeDefined();
  expect(
    within(dialog).getByText("Spending limit for each round: $0.50 to $0.75"),
  ).toBeDefined();
  expect(fetchMock).not.toHaveBeenCalledWith(
    "/api/settings",
    expect.objectContaining({ method: "POST" }),
  );
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Change settings" }),
  );
  await vi.waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(JSON.parse(post?.[1]?.body as string)).toEqual({
    ...settingsInForce().settings,
    objectives: { accuracy: 0.7, grade: 1 },
    spending_limit: 0.75,
  });
  expect(save.disabled).toBe(true);
});

it("keeps the dialog open with the reason when a change is refused", async () => {
  stubApi({
    "/api/settings": settingsInForce(),
    "POST /api/settings": new Response(
      JSON.stringify({ detail: "Sign in first." }),
      { status: 401 },
    ),
  });
  renderAs(DANA, <SettingsPage />);
  await screen.findByRole("button", { name: "Save changes" });
  fireEvent.change(input("Approval limit"), { target: { value: "2000" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  fireEvent.click(screen.getByRole("button", { name: "Change settings" }));
  expect(await screen.findByText("Sign in first.")).toBeDefined();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(input("Approval limit").value).toBe("1000.00");
});

it("shows the values with the reason to a handler who can't change them", async () => {
  stubApi({ "/api/settings": settingsInForce({ changes: [] }) });
  renderAs(MARCUS, <SettingsPage />);
  expect(
    await screen.findByText(
      "You can see the settings but not change them. Only a handler who can sign off payouts over the limit can.",
    ),
  ).toBeDefined();
  expect(input("Approval limit").disabled).toBe(true);
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText(/Nobody has changed a setting yet/)).toBeDefined();
});

it("switches the appearance and remembers it", async () => {
  stubApi({ "/api/settings": settingsInForce() });
  renderAs(MARCUS, <SettingsPage />);
  await screen.findByRole("table", { name: "Models allowed" });
  const choices: [string, string][] = [
    ["Dark", "dark"],
    ["Light", "light"],
    ["Same as the computer", "system"],
  ];
  expect(savedTheme()).toBe("system");
  for (const [label, theme] of choices) {
    fireEvent.click(screen.getByRole("radio", { name: label }));
    expect(document.documentElement.dataset.theme).toBe(theme);
    expect(savedTheme()).toBe(theme);
  }
});

it("says when the backend isn't responding", async () => {
  stubApi({});
  renderAs(DANA, <SettingsPage />);
  expect(
    await screen.findByText(/The backend isn't responding\./),
  ).toBeDefined();
});
