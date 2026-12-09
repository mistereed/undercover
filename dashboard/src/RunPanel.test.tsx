import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunPanel } from "./RunPanel";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const RUN = {
  run_id: 1,
  cap: 5,
  todos: [
    { text: "CLM-1001 Maya Patel, trip delay", status: "done" },
    { text: "CLM-1002 Tom Becker, baggage", status: "in_progress" },
    { text: "CLM-1003 Aiko Tanaka, emergency medical", status: "to_do" },
    { text: "CLM-1004 Lena Fischer, baggage", status: "left_for_handler" },
  ],
  summary: null,
  started_at: "2026-12-09T15:00:00+00:00",
  finished_at: null,
};

it("says when there are no runs yet", async () => {
  stubApi({ "/api/runs/latest": null });
  render(<RunPanel />);
  expect(await screen.findByText("No runs yet.")).toBeDefined();
});

it("shows a run in progress with each item's status", async () => {
  stubApi({ "/api/runs/latest": RUN });
  render(<RunPanel />);
  const list = await screen.findByRole("list", { name: "To-do list" });
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(4);
  expect(within(items[0]).getByText("Done").className).toBe("state todo-done");
  expect(within(items[1]).getByText("In progress")).toBeDefined();
  expect(within(items[2]).getByText("To do")).toBeDefined();
  expect(within(items[3]).getByText("Left for a handler").className).toBe(
    "state todo-left_for_handler",
  );
  expect(
    screen.getByText(/capped at 5 claims\. The agent is working\./),
  ).toBeDefined();
  expect(screen.queryByRole("heading", { name: "Summary" })).toBeNull();
});

it("shows the summary once the run is finished", async () => {
  stubApi({
    "/api/runs/latest": {
      ...RUN,
      cap: 1,
      todos: [],
      summary: "Worked 4 claims: 3 approved, 1 left for a handler.",
      finished_at: "2026-12-09T15:05:00+00:00",
    },
  });
  render(<RunPanel />);
  expect(await screen.findByRole("heading", { name: "Summary" })).toBeDefined();
  expect(
    screen.getByText("Worked 4 claims: 3 approved, 1 left for a handler."),
  ).toBeDefined();
  expect(screen.getByText(/capped at 1 claim\. Finished/)).toBeDefined();
  expect(
    screen.getByText("The agent is planning its to-do list."),
  ).toBeDefined();
});

it("refreshes every two seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({ "/api/runs/latest": RUN });
  render(<RunPanel />);
  await screen.findByRole("list", { name: "To-do list" });
  expect(fetchMock).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(2000);
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("says when the backend isn't responding", async () => {
  stubApi({});
  render(<RunPanel />);
  expect(
    await screen.findByText("The backend isn't responding."),
  ).toBeDefined();
});
