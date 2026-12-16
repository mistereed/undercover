import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Queue } from "./Queue";
import { CLAIMS, dispatchDetail, stubApi } from "./testing";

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

it("shows the latest dispatch above the queue", async () => {
  stubApi({
    "/api/claims": CLAIMS,
    "/api/dispatches/latest": dispatchDetail(),
  });
  render(<Queue />);
  expect(
    await screen.findByRole("table", { name: "Claims in this dispatch" }),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "The latest dispatch" }),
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

it("keeps its rows while a refresh is in flight, and when one fails", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const fetchMock = stubApi({
    "/api/claims": CLAIMS,
    "/api/dispatches/latest": dispatchDetail(),
  });
  render(<Queue />);
  const table = await screen.findByRole("table", { name: "Claims queue" });
  const before = table.textContent;

  const fails: (() => void)[] = [];
  fetchMock.mockImplementation(
    () =>
      new Promise<Response>((_, reject) => {
        fails.push(() => {
          reject(new Error("Failed to fetch"));
        });
      }),
  );
  await vi.advanceTimersByTimeAsync(6500);
  expect(fails).toHaveLength(2);
  expect(screen.getByRole("table", { name: "Claims queue" })).toBe(table);
  expect(table.textContent).toBe(before);
  expect(screen.queryByText(/Loading/)).toBeNull();

  fails.forEach((fail) => {
    fail();
  });
  expect(await screen.findAllByRole("alert")).not.toHaveLength(0);
  expect(table.textContent).toBe(before);
  vi.useRealTimers();
});
