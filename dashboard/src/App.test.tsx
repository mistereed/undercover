import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { CLAIMS, claimDetail, stubApi } from "./testing";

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
  stubApi({ "/api/claims": CLAIMS });
  render(<App />);
  expect(screen.getByRole("heading", { name: "UnderCover" })).toBeDefined();
  expect(await screen.findByText("Maya Patel")).toBeDefined();
  expect(
    screen.getByRole("link", { name: "Queue" }).getAttribute("aria-current"),
  ).toBe("page");
});

it("routes to a claim and to the instructions", async () => {
  stubApi({
    "/api/claims": CLAIMS,
    "/api/claims/CLM-1003": claimDetail(),
    "/api/instructions": { queue: "Run the queue.", claim: "Decide claims." },
  });
  render(<App />);
  go("#/claims/CLM-1003");
  expect(
    await screen.findByText("Broken wrist on a temple stair"),
  ).toBeDefined();
  go("#/instructions");
  expect(await screen.findByText("Decide claims.")).toBeDefined();
});
