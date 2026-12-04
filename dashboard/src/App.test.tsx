import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { CLAIMS, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the masthead and the queue", async () => {
  stubApi({ "/api/claims": CLAIMS });
  render(<App />);
  expect(screen.getByRole("heading", { name: "UnderCover" })).toBeDefined();
  expect(await screen.findByText("Maya Patel")).toBeDefined();
});
