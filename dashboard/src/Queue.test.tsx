import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Queue } from "./Queue";
import { CLAIMS, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("lists each claim with where it stands", async () => {
  stubApi({ "/api/claims": CLAIMS });
  render(<Queue />);
  const row = (await screen.findByText("Maya Patel")).closest("tr");
  if (!row) throw new Error("no row");
  const cells = within(row);
  expect(
    cells.getByRole("link", { name: "CLM-1001" }).getAttribute("href"),
  ).toBe("#/claims/CLM-1001");
  expect(cells.getByText("Trip delay")).toBeDefined();
  expect(cells.getByText("Jun 24, 2026")).toBeDefined();
  expect(cells.getAllByText("$420.00")).toHaveLength(2);
  expect(cells.getByText("Decided")).toBeDefined();
  expect(cells.getByText("Approved")).toBeDefined();
  expect(screen.getByText("Waiting").className).toBe("state state-waiting");
  expect(screen.getByText("$1,250.00")).toBeDefined();
});

it("shows the agent's latest run above the queue", async () => {
  stubApi({
    "/api/claims": CLAIMS,
    "/api/runs/latest": {
      run_id: 1,
      cap: 2,
      todos: [{ text: "CLM-1001 Maya Patel, trip delay", status: "done" }],
      summary: null,
      started_at: "2026-12-09T15:00:00+00:00",
      finished_at: null,
    },
  });
  render(<Queue />);
  expect(
    await screen.findByText("CLM-1001 Maya Patel, trip delay"),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "The agent's run" }),
  ).toBeDefined();
});

it("refreshes the queue every two seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({ "/api/claims": CLAIMS });
  const claimCalls = () =>
    fetchMock.mock.calls.filter(([url]) => url === "/api/claims").length;
  render(<Queue />);
  await screen.findByText("Maya Patel");
  expect(claimCalls()).toBe(1);
  await vi.advanceTimersByTimeAsync(2000);
  expect(claimCalls()).toBe(2);
});

it("says when the backend isn't responding", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<Queue />);
  expect(
    await screen.findAllByText("The backend isn't responding."),
  ).toHaveLength(2);
});

it("shows loading at first", () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() => new Promise(() => undefined)),
  );
  render(<Queue />);
  expect(screen.getByText("Loading the queue…")).toBeDefined();
});
