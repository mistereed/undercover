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
  VERSION_1,
  VERSION_2,
  VERSION_2_DETAIL,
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

it("routes to a claim, the configuration and one of its versions", async () => {
  stubApi({
    "/api/me": DANA,
    "/api/claims": CLAIMS,
    "/api/claims/CLM-1003": claimDetail(),
    "/api/configurations": [VERSION_2, VERSION_1],
    "/api/configurations/2": VERSION_2_DETAIL,
  });
  render(<App />);
  await screen.findByText("Maya Patel");
  go("#/claims/CLM-1003");
  expect(
    await screen.findByText("Broken wrist on a temple stair"),
  ).toBeDefined();
  expect(
    screen.getByRole("link", { name: "Queue" }).getAttribute("aria-current"),
  ).toBe("page");
  go("#/configuration");
  expect(await screen.findByRole("table", { name: "Versions" })).toBeDefined();
  expect(screen.queryByRole("link", { name: /instructions/i })).toBeNull();
  const link = screen.getByRole("link", { name: "Configuration" });
  expect(link.getAttribute("aria-current")).toBe("page");
  go("#/configuration/2");
  expect(
    await screen.findByRole("heading", { name: "What changed from version 1" }),
  ).toBeDefined();
  expect(link.getAttribute("aria-current")).toBe("page");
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
