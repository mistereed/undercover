import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import { onSignInChange, signIn, signOut } from "./auth";
import { CLAIMS, DANA, stubApi } from "./testing";

let change: (email: string | null) => void;

beforeEach(() => {
  vi.mocked(onSignInChange).mockImplementation((callback) => {
    change = callback;
    callback(null);
    return () => undefined;
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function enter() {
  fireEvent.change(screen.getByLabelText("Email address"), {
    target: { value: DANA_EMAIL },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "secret" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

const DANA_EMAIL = "dana.whitfield@undercover.example";

it.each(["", "#/scoreboard", "#/claims/CLM-1001"])(
  "shows only the sign-in page at %j without a session",
  (hash) => {
    window.location.hash = hash;
    const fetchMock = stubApi({});
    render(<App />);
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeDefined();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  },
);

it("shows Supabase's message when a sign-in fails", async () => {
  vi.mocked(signIn).mockRejectedValueOnce(
    new Error("Invalid login credentials"),
  );
  stubApi({});
  render(<App />);
  enter();
  expect(await screen.findByText("Invalid login credentials")).toBeDefined();
  expect(signIn).toHaveBeenCalledWith(DANA_EMAIL, "secret");
});

it("shows who is signed in, and signs out to the sign-in page", async () => {
  stubApi({ "/api/me": DANA, "/api/claims": CLAIMS });
  render(<App />);
  act(() => {
    change(DANA_EMAIL);
  });
  expect(
    await screen.findByText("Dana Whitfield, Senior Claims Handler"),
  ).toBeDefined();
  vi.mocked(signOut).mockImplementationOnce(() => {
    change(null);
    return Promise.resolve();
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Email address")).toBeDefined();
});

it("says why someone who isn't a handler can't come in", async () => {
  const detail = "someone@example.com isn't one of our claims handlers.";
  stubApi({
    "/api/me": new Response(JSON.stringify({ detail }), { status: 403 }),
  });
  render(<App />);
  act(() => {
    change("someone@example.com");
  });
  expect(await screen.findByText(detail)).toBeDefined();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeDefined();
  expect(screen.queryByRole("navigation")).toBeNull();
});
