import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StateLabel } from "./StateLabel";

afterEach(cleanup);

it("labels a claim left for a handler", () => {
  render(<StateLabel status="needs_handler" />);
  expect(screen.getByText("Left for a handler").className).toBe(
    "state state-needs_handler",
  );
});
