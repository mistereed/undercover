import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { EvaluationPage } from "./EvaluationPage";
import { evaluationDetail, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows each claim beside the handler's decision, with the misses marked", async () => {
  stubApi({ "/api/evaluations/4": evaluationDetail() });
  render(<EvaluationPage runId="4" />);
  const table = await screen.findByRole("table", {
    name: "Claims in this evaluation",
  });
  const [right, miss] = within(table).getAllByRole("row").slice(1);
  expect(right.className).toBe("");
  expect(within(right).getByText("Right")).toBeDefined();
  expect(within(right).getAllByText("Approved, $50.00")).toHaveLength(2);
  expect(miss.className).toBe("miss");
  expect(within(miss).getByText("Miss").className).toBe("state miss-label");
  expect(within(miss).getByText("Declined")).toBeDefined();
  expect(within(miss).getByText("Not decided")).toBeDefined();
  expect(within(miss).getByText("$50.00")).toBeDefined();
  expect(
    within(miss)
      .getByRole("link", { name: "CLM-1015-E4" })
      .getAttribute("href"),
  ).toBe("#/claims/CLM-1015-E4");
});

it("shows the evaluation's measures", async () => {
  stubApi({ "/api/evaluations/4": evaluationDetail() });
  render(<EvaluationPage runId="4" />);
  expect(
    await screen.findByRole("heading", { name: "Evaluation 4" }),
  ).toBeDefined();
  expect(screen.getByText("Finished").className).toBe("state run-finished");
  expect(screen.getByText(/Evaluation set, tiny five, 2 claims/)).toBeDefined();
  expect(screen.getByText("80%")).toBeDefined();
  expect(screen.getByText("60%")).toBeDefined();
  expect(screen.getByText("90%")).toBeDefined();
  expect(screen.getByText("$1,550.00")).toBeDefined();
  expect(screen.getByText("$0.0246")).toBeDefined();
  expect(screen.getByText("$0.0123, 41 s")).toBeDefined();
  expect(screen.getByText("1 min 35 s")).toBeDefined();
});

it("shows the judge's grade and two checks on each claim, and the judge's cost", async () => {
  stubApi({ "/api/evaluations/4": evaluationDetail() });
  render(<EvaluationPage runId="4" />);
  const table = await screen.findByRole("table", {
    name: "Claims in this evaluation",
  });
  const [head, graded, ungraded] = within(table).getAllByRole("row");
  const cells = (row: HTMLElement) => {
    const heads = [...head.children].map((h) => h.textContent);
    return ["Grade", "Same grounds", "Same section"].map(
      (name) => row.children[heads.indexOf(name)].textContent,
    );
  };
  expect(cells(graded)).toEqual(["B 1.84", "Yes", "No"]);
  expect(cells(ungraded)).toEqual(["Not graded", "–", "–"]);
  expect(screen.getByText("1.42")).toBeDefined();
  expect(screen.getByText("Judge's cost").nextElementSibling?.textContent).toBe(
    "$0.0037",
  );
});

it("says when the evaluation can't be loaded", async () => {
  stubApi({});
  render(<EvaluationPage runId="9" />);
  expect(await screen.findByText("Couldn't load evaluation 9.")).toBeDefined();
});
