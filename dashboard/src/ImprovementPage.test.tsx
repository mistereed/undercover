import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Round } from "./api";
import { ImprovementPage } from "./ImprovementPage";
import {
  aRound,
  aTriedRound,
  DANA,
  MARCUS,
  RECIPES,
  renderAs,
  settingsInForce,
  stubApi,
  VERSION_1,
  VERSION_2,
  WAITING_CHANGE,
  WAITING_RECIPE,
} from "./testing";
import { VersionChart } from "./VersionChart";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const HELD_OUT = {
  runs: 2,
  decision_accuracy: 0.72,
  accuracy: 0.68,
  grade: 1.5,
  cost_per_claim: 0.0011,
  seconds_per_claim: 40,
};

function page(
  rounds: Round[],
  {
    handler = DANA,
    routes = {},
  }: { handler?: typeof DANA; routes?: object } = {},
) {
  const fetchMock = stubApi({
    "/api/rounds": rounds,
    "/api/configurations": [VERSION_2, { ...VERSION_1, held_out: HELD_OUT }],
    "/api/settings": settingsInForce(),
    "/api/recipes": RECIPES,
    ...routes,
  });
  renderAs(handler, <ImprovementPage />);
  return fetchMock;
}

function button(name: string) {
  return screen.getByRole<HTMLButtonElement>("button", { name });
}

it.each([
  [
    aRound({ stage: "first_evaluations", progress: 2 }),
    "Running the current version's first evaluations: 2 of 3.",
    "First evaluations",
  ],
  [
    aRound(),
    "The improver is reading the results and preparing a change.",
    "Improver working",
  ],
  [
    aRound({ stage: "change_waiting" }),
    /has proposed a change/,
    "Change approval",
  ],
  [
    aRound({ version: 2 }),
    /Version 2 is approved\. The improver is about to evaluate it/,
    "Evaluations",
  ],
  [
    aRound({ stage: "evaluations", progress: 1, version: 2 }),
    "Evaluating version 2: 1 of 3.",
    "Evaluations",
  ],
  [aTriedRound(), /Version 2 was kept\. It improved accuracy\./, "Verdict"],
  [
    aTriedRound({ stage: "improver_working" }),
    /The improver is finishing the round/,
    "Verdict",
  ],
  [
    aTriedRound({ stage: "recipe_waiting" }),
    /has proposed a new recipe/,
    "Recipe approval",
  ],
  [
    aTriedRound({ stage: "finished", kept: false, why: "It missed" }),
    "Version 2 was rolled back. It missed.",
    "Finished",
  ],
  [
    aRound({ stage: "finished" }),
    "The round finished with no version tried.",
    "Finished",
  ],
  [
    aRound({ stage: "stopped", note: "Dana Whitfield stopped it" }),
    "Dana Whitfield stopped it. Version 1 stays the current version.",
    "Stopped",
  ],
  [
    aRound({ stage: "stopped", note: "Something went wrong." }),
    /^Something went wrong\. Version 1 stays the current version\.$/,
    "Stopped",
  ],
  [
    aTriedRound({ stage: "stopped", note: null }),
    /The round was stopped\. Version 2 was kept/,
    "Stopped",
  ],
])("shows where the round has got to (%#)", async (round, text, step) => {
  page([round]);
  expect((await screen.findByRole("status")).textContent).toMatch(text);
  const steps = screen.getByRole("list", { name: "The round's steps" });
  expect(
    within(steps)
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("aria-current") === "step")
      ?.textContent,
  ).toBe(step);
});

it("shows a waiting change with its diff, the models and the reason, and approves it", async () => {
  const fetchMock = page([WAITING_CHANGE], {
    routes: {
      "/api/rounds/1": WAITING_CHANGE,
      "POST /api/rounds/1/decision": { round_id: 1 },
    },
  });
  const panel = await screen.findByRole("region", {
    name: "Change waiting for approval",
  });
  within(panel).getByText("openai/gpt-6-luna, low effort");
  within(panel).getByText("openai/gpt-6-luna, medium effort");
  within(panel).getByText("The agent approves claims with documents missing.");
  const diff = within(panel).getByRole("figure");
  expect(diff.textContent).toContain("Refer a claim with no receipts.");

  fireEvent.click(button("Approve change"));
  const dialog = screen.getByRole("dialog", { hidden: true });
  expect(dialog.textContent).toContain("Approve change?");
  fireEvent.click(
    within(dialog).getByRole("button", {
      name: "Approve change",
      hidden: true,
    }),
  );
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/rounds/1/decision",
      expect.objectContaining({
        body: JSON.stringify({ approved: true, reason: "" }),
      }),
    );
  });
});

it("needs a reason to reject, and shows why an answer was refused", async () => {
  const detail = "A dispatch is running.";
  const fetchMock = page([WAITING_RECIPE], {
    routes: {
      "/api/rounds/1": WAITING_RECIPE,
      "POST /api/rounds/1/decision": new Response(JSON.stringify({ detail }), {
        status: 409,
      }),
    },
  });
  await screen.findByRole("region", { name: "Recipe waiting for approval" });
  fireEvent.click(button("Reject recipe"));
  const dialog = screen.getByRole("dialog", { hidden: true });
  const reject = within(dialog).getByRole<HTMLButtonElement>("button", {
    name: "Reject recipe",
    hidden: true,
  });
  expect(reject.disabled).toBe(true);
  fireEvent.change(within(dialog).getByRole("textbox", { hidden: true }), {
    target: { value: " Too vague. " },
  });
  expect(reject.disabled).toBe(false);
  fireEvent.click(reject);
  expect(await within(dialog).findByText(detail)).toBeDefined();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/rounds/1/decision",
    expect.objectContaining({
      body: JSON.stringify({ approved: false, reason: "Too vague." }),
    }),
  );
});

it("lists the rounds with the scores before and after, the verdict and the cost", async () => {
  const decisions = [
    {
      kind: "change" as const,
      proposal_reason: "A rule for every claim.",
      approved: false,
      reason: "Too many rules.",
      handler: "Dana Whitfield",
      at: "2026-12-16T15:05:00+00:00",
    },
    {
      kind: "change" as const,
      proposal_reason: "One general rule.",
      approved: true,
      reason: "",
      handler: "Dana Whitfield",
      at: "2026-12-16T15:09:00+00:00",
    },
  ];
  page([
    aRound({ round_id: 3 }),
    aRound({
      round_id: 2,
      stage: "stopped",
      note: "Dana Whitfield stopped it",
    }),
    aTriedRound({ stage: "finished", decisions }),
    aRound({ round_id: 0, stage: "finished" }),
  ]);
  const table = await screen.findByRole("table", { name: "Rounds so far" });
  const [, working, stopped, tried, nothing] =
    within(table).getAllByRole("row");
  expect(working.textContent).toContain("Not yet");
  expect(stopped.textContent).toContain("Stopped");
  expect(nothing.textContent).toContain("No version tried");
  expect(
    within(tried)
      .getAllByRole("cell")
      .slice(3)
      .map((cell) => cell.textContent),
  ).toEqual([
    "68%→, then 80%",
    "1.50→, then 1.42",
    "$0.0011→, then $0.0013",
    "40 s→, then 44 s",
    "$0.0975",
  ]);
  expect(within(tried).getByText("Kept")).toBeDefined();
  expect(within(tried).getByText("It improved accuracy")).toBeDefined();

  const answers = screen.getByRole("table", {
    name: "Approvals and rejections",
  });
  const [, approved, rejected] = within(answers).getAllByRole("row");
  expect(approved.textContent).toContain("One general rule.");
  expect(approved.textContent).toContain("Dana Whitfield");
  expect(rejected.textContent).toContain("Too many rules.");
});

it("charts the accuracy and the grade of each version tried", async () => {
  page([]);
  const accuracy = await screen.findByRole("group", {
    name: "Held-out accuracy",
  });
  const points = (chart: HTMLElement) =>
    within(chart)
      .getAllByRole("img")
      .map((point) => point.getAttribute("aria-label"));
  expect(points(accuracy)).toEqual([
    "Version 1: 68%, Current",
    "Version 2: 72%, Rolled back",
  ]);
  const grades = screen.getByRole("group", { name: "Held-out grade, of 3" });
  expect(points(grades)).toEqual([
    "Version 1: 1.50, Current",
    "Version 2: 1.42, Rolled back",
  ]);
  const [first] = within(accuracy).getAllByRole("img");
  fireEvent.focus(first);
  expect(screen.getByText("Version 1, current")).toBeDefined();
  fireEvent.blur(first);
  fireEvent.pointerEnter(first);
  fireEvent.pointerLeave(first);
  expect(screen.queryByText("Version 1, current")).toBeNull();
});

it("leaves an ungraded version off the grade's chart, and says when there are none", () => {
  const { objectives } = settingsInForce().settings;
  const ungraded = { ...VERSION_1, held_out: { ...HELD_OUT, grade: null } };
  render(<VersionChart versions={[ungraded]} objectives={objectives} />);
  expect(screen.getAllByRole("img")).toHaveLength(1);
  cleanup();
  render(<VersionChart versions={[VERSION_1]} objectives={objectives} />);
  expect(
    screen.getByText(/No version has run on the held-out claims yet/),
  ).toBeDefined();
});

it("opens each version of the recipe to what it changed", async () => {
  page([]);
  const second = (await screen.findByText("Recipe version 2")).closest(
    "details",
  );
  const diff = within(second as HTMLElement).getByRole("figure", {
    hidden: true,
  });
  expect(diff.textContent).toContain("Find what the mistakes share.");
});

it("starts a round and stops one, each after a confirmation", async () => {
  const fetchMock = page([], {
    routes: { "POST /api/rounds": { round_id: 1 } },
  });
  expect(await screen.findByText("No rounds yet")).toBeDefined();
  const confirm = (name: string) => {
    fireEvent.click(button(name));
    const dialog = screen.getByRole("dialog", { hidden: true });
    fireEvent.click(within(dialog).getByRole("button", { name, hidden: true }));
  };
  confirm("Start round");
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/rounds",
      expect.objectContaining({ method: "POST" }),
    );
  });
  cleanup();

  const stopping = page([aTriedRound()], {
    routes: { "POST /api/rounds/1/stop": { round_id: 1 } },
  });
  await screen.findByRole("button", { name: "Stop round" });
  confirm("Stop round");
  await vi.waitFor(() => {
    expect(stopping).toHaveBeenCalledWith(
      "/api/rounds/1/stop",
      expect.objectContaining({ method: "POST" }),
    );
  });
});

it("says why Marcus Oyelaran can't act on a round", async () => {
  page([WAITING_CHANGE], {
    handler: MARCUS,
    routes: { "/api/rounds/1": WAITING_CHANGE },
  });
  await screen.findByRole("region", { name: "Change waiting for approval" });
  expect(
    screen.getByText(/You can follow a round but not start, stop/),
  ).toBeDefined();
  for (const name of [
    "Start round",
    "Stop round",
    "Approve change",
    "Reject change",
  ])
    expect(screen.queryByRole("button", { name })).toBeNull();
});

it("says when the backend isn't responding", async () => {
  stubApi({});
  renderAs(DANA, <ImprovementPage />);
  expect(
    await screen.findByText(/The backend isn't responding\./),
  ).toBeDefined();
});
