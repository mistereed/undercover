import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Instructions } from "./Instructions";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows both sets of instructions, read only", async () => {
  stubApi({
    "/api/instructions": {
      queue: "You are running the claims queue.",
      claim: "You are working one claim.",
    },
  });
  render(<Instructions />);
  expect(
    await screen.findByText("You are running the claims queue."),
  ).toBeDefined();
  expect(screen.getByText("You are working one claim.")).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "Running the queue" }),
  ).toBeDefined();
  expect(
    screen.getByRole("heading", { name: "Working a claim" }),
  ).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("says when the backend isn't responding", async () => {
  stubApi({});
  render(<Instructions />);
  expect(
    await screen.findByText("The backend isn't responding."),
  ).toBeDefined();
});
