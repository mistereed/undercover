import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunPanel } from "./RunPanel";
import { dispatchDetail, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("says when there are no dispatches yet", async () => {
  stubApi({ "/api/dispatches/latest": null });
  render(<RunPanel />);
  expect(await screen.findByText("No dispatches yet.")).toBeDefined();
});

it("shows a running dispatch's claims and where each stands", async () => {
  stubApi({ "/api/dispatches/latest": dispatchDetail() });
  render(<RunPanel />);
  const table = await screen.findByRole("table", {
    name: "Claims in this dispatch",
  });
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows).toHaveLength(3);
  expect(within(rows[0]).getByRole("link", { name: "CLM-1001" })).toBeDefined();
  expect(within(rows[0]).getByText("$420.00")).toBeDefined();
  expect(within(rows[1]).getByText("Waiting for sign-off")).toBeDefined();
  expect(within(rows[2]).getByText("In progress")).toBeDefined();
  expect(screen.getByText("Running").className).toBe("state run-running");
  expect(
    screen.getByText(
      /up to 3 claim agents at once\. The claim agents are working\./,
    ),
  ).toBeDefined();
  expect(screen.getByText("Version 2")).toBeDefined();
  expect(screen.getByText("$0.0423")).toBeDefined();
  expect(screen.getByText("1 min 23 s")).toBeDefined();
  expect(screen.queryByRole("heading", { name: "Summary" })).toBeNull();
});

it("shows the summary from the records once the dispatch is finished", async () => {
  const detail = dispatchDetail();
  stubApi({
    "/api/dispatches/latest": {
      ...detail,
      run: {
        ...detail.run,
        n: 1,
        status: "finished",
        finished_at: "2026-12-15T15:01:23+00:00",
      },
      summary: { ...detail.summary, left_for_handler: ["CLM-1005"] },
      seconds: 42,
    },
  });
  render(<RunPanel />);
  expect(await screen.findByRole("heading", { name: "Summary" })).toBeDefined();
  expect(screen.getByText("2 approved, 0 declined, 0 referred.")).toBeDefined();
  expect(
    screen.getByText("CLM-1002 is waiting for a sign-off of $1,250.00."),
  ).toBeDefined();
  expect(screen.getByText("CLM-1005 is left for a handler.")).toBeDefined();
  expect(
    screen.getByText("CLM-1004 is still in progress for the next dispatch."),
  ).toBeDefined();
  expect(
    screen.getByText(/up to 1 claim agent at once\. Finished/),
  ).toBeDefined();
  expect(screen.getByText("42 s")).toBeDefined();
});

it("says when a dispatch stopped before it finished", async () => {
  const detail = dispatchDetail();
  stubApi({
    "/api/dispatches/latest": {
      ...detail,
      run: { ...detail.run, status: "stopped" },
      claims: [],
    },
  });
  render(<RunPanel />);
  expect(
    await screen.findByText(/The next dispatch carries on its claims\./),
  ).toBeDefined();
  expect(screen.getByText("Stopped").className).toBe("state run-stopped");
  expect(screen.getByText("There were no claims to work.")).toBeDefined();
});

it("refreshes every two seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({ "/api/dispatches/latest": dispatchDetail() });
  render(<RunPanel />);
  await screen.findByRole("table", { name: "Claims in this dispatch" });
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

function refusal(status: number, detail: string) {
  return new Response(JSON.stringify({ detail }), { status });
}

it("chooses from 1 to 25 claim agents at once, 3 to start with", async () => {
  stubApi({ "/api/dispatches/latest": null });
  render(<RunPanel />);
  await screen.findByText("No dispatches yet.");
  const input = screen.getByLabelText<HTMLInputElement>("Claim agents at once");
  expect(input.value).toBe("3");
  expect(input.min).toBe("1");
  expect(input.max).toBe("25");
});

it("starts a dispatch with the N chosen", async () => {
  const fetchMock = stubApi({
    "/api/dispatches/latest": null,
    "POST /api/dispatches": { n: 7 },
  });
  render(<RunPanel />);
  await screen.findByText("No dispatches yet.");
  fireEvent.change(screen.getByLabelText("Claim agents at once"), {
    target: { value: "7" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith("/api/dispatches", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer dana-token",
      },
      body: JSON.stringify({ n: 7 }),
    });
  });
});

it("can't start another dispatch while one is running", async () => {
  stubApi({ "/api/dispatches/latest": dispatchDetail() });
  render(<RunPanel />);
  await screen.findByRole("table", { name: "Claims in this dispatch" });
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: "Start dispatch" })
      .disabled,
  ).toBe(true);
});

it.each([
  [409, "A dispatch or an evaluation is already running."],
  [503, "The agent's service isn't running. Start it with npm run dev."],
])("shows the reason a start was refused (%i)", async (status, detail) => {
  stubApi({
    "/api/dispatches/latest": null,
    "POST /api/dispatches": refusal(status, detail),
  });
  render(<RunPanel />);
  await screen.findByText("No dispatches yet.");
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  expect(await screen.findByText(detail)).toBeDefined();
});
