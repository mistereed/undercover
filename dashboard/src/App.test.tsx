import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import {
  CLAIMS,
  claimDetail,
  DANA,
  evaluationDetail,
  evaluationRun,
  MEASURES,
  stubApi,
} from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function go(hash: string) {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

it("shows the masthead and the queue", async () => {
  stubApi({ "/api/me": DANA, "/api/claims": CLAIMS });
  render(<App />);
  expect(await screen.findByText("Maya Patel")).toBeDefined();
  expect(screen.getByRole("heading", { name: "UnderCover" })).toBeDefined();
  expect(
    screen.getByRole("link", { name: "Queue" }).getAttribute("aria-current"),
  ).toBe("page");
});

it("routes to a claim and to the instructions", async () => {
  stubApi({
    "/api/me": DANA,
    "/api/claims": CLAIMS,
    "/api/claims/CLM-1003": claimDetail(),
    "/api/instructions": { claim: "Decide claims." },
  });
  render(<App />);
  await screen.findByText("Maya Patel");
  go("#/claims/CLM-1003");
  expect(
    await screen.findByText("Broken wrist on a temple stair"),
  ).toBeDefined();
  go("#/instructions");
  expect(await screen.findByText("Decide claims.")).toBeDefined();
});

it("routes to the scoreboard and to an evaluation", async () => {
  stubApi({
    "/api/me": DANA,
    "/api/claims": CLAIMS,
    "/api/evaluations": [{ run: evaluationRun(), measures: MEASURES }],
    "/api/evaluations/4": evaluationDetail(),
  });
  render(<App />);
  await screen.findByText("Maya Patel");
  go("#/scoreboard");
  expect(
    await screen.findByRole("table", { name: "Evaluations" }),
  ).toBeDefined();
  const link = screen.getByRole("link", { name: "Scoreboard" });
  expect(link.getAttribute("aria-current")).toBe("page");
  go("#/evaluations/4");
  expect(
    await screen.findByRole("table", { name: "Claims in this evaluation" }),
  ).toBeDefined();
  expect(link.getAttribute("aria-current")).toBe("page");
});
