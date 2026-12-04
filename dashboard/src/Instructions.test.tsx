import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Instructions } from "./Instructions";
import { stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the agent's instructions, read only", async () => {
  stubApi({ "/api/instructions": { text: "You are the UnderCover Agent." } });
  render(<Instructions />);
  expect(
    await screen.findByText("You are the UnderCover Agent."),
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
