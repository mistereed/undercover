import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Scoreboard } from "./Scoreboard";
import { MEASURES, evaluationRun, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const NEWER = {
  run: evaluationRun({
    run_id: 6,
    eval_set: "held_out",
    tiny: false,
    n: 25,
    status: "stopped",
  }),
  measures: {
    ...MEASURES,
    decision_accuracy: 0.52,
    cost_of_mistakes: 4250.5,
    grade: null,
  },
};
const OLDER = { run: evaluationRun(), measures: MEASURES };

it("lists the evaluations newest first with every measure and its unit", async () => {
  stubApi({ "/api/evaluations": [NEWER, OLDER] });
  render(<Scoreboard />);
  const table = await screen.findByRole("table", { name: "Evaluations" });
  const [newer, older] = within(table).getAllByRole("row").slice(1);
  expect(within(newer).getByRole("link").textContent).toBe("Evaluation 6");
  expect(within(newer).getByText("Held-out set")).toBeDefined();
  expect(within(newer).getByText("Stopped").className).toBe(
    "state run-stopped",
  );
  expect(within(newer).getByText("52%")).toBeDefined();
  expect(within(newer).getByText("$4,250.50")).toBeDefined();
  expect(within(newer).getByText("Not graded")).toBeDefined();
  expect(
    within(older)
      .getByRole("link", { name: "Evaluation 4" })
      .getAttribute("href"),
  ).toBe("#/evaluations/4");
  expect(within(older).getByText("Evaluation set, tiny five")).toBeDefined();
  expect(
    within(older).getByText(/2 claims, N=5, openai\/gpt-6-luna/),
  ).toBeDefined();
  for (const text of [
    "80%",
    "60%",
    "90%",
    "1.42",
    "$1,550.00",
    "$0.0123",
    "41 s",
    "1 min 35 s",
  ]) {
    expect(within(older).getAllByText(text).length).toBeGreaterThan(0);
  }
});

it("says when there are no evaluations yet", async () => {
  stubApi({ "/api/evaluations": [] });
  render(<Scoreboard />);
  expect(await screen.findByText("No evaluations yet.")).toBeDefined();
});

it("starts an evaluation of the set, whole or tiny, with N", async () => {
  const fetchMock = stubApi({
    "/api/evaluations": [],
    "POST /api/evaluations": { eval_set: "held_out", tiny: true, n: 5 },
  });
  render(<Scoreboard />);
  await screen.findByText("No evaluations yet.");
  const set = screen.getByLabelText<HTMLSelectElement>("Set");
  expect([...set.options].map((o) => o.text)).toEqual([
    "Evaluation set",
    "Held-out set",
  ]);
  const claims = screen.getByLabelText<HTMLSelectElement>("Claims");
  expect([...claims.options].map((o) => o.text)).toEqual([
    "All 25",
    "The tiny five",
  ]);
  const n = screen.getByLabelText<HTMLInputElement>("Claim agents at once");
  expect([n.value, n.min, n.max]).toEqual(["3", "1", "25"]);
  fireEvent.change(set, { target: { value: "held_out" } });
  fireEvent.change(claims, { target: { value: "tiny" } });
  fireEvent.change(n, { target: { value: "5" } });
  fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith("/api/evaluations", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer dana-token",
      },
      body: JSON.stringify({ eval_set: "held_out", tiny: true, n: 5 }),
    });
  });
});

it("shows the reason a start was refused", async () => {
  const detail = "A dispatch or an evaluation is already running.";
  stubApi({
    "/api/evaluations": [],
    "POST /api/evaluations": new Response(JSON.stringify({ detail }), {
      status: 409,
    }),
  });
  render(<Scoreboard />);
  await screen.findByText("No evaluations yet.");
  fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
  expect(await screen.findByText(detail)).toBeDefined();
});

it("can't start another evaluation while one is running", async () => {
  stubApi({
    "/api/evaluations": [
      { run: evaluationRun({ status: "running" }), measures: MEASURES },
    ],
  });
  render(<Scoreboard />);
  await screen.findByText("Running");
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Start evaluation" })
      .disabled,
  ).toBe(true);
});

it("says when the backend isn't responding", async () => {
  stubApi({});
  render(<Scoreboard />);
  expect(
    await screen.findByText("The backend isn't responding."),
  ).toBeDefined();
});
