import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SignOff } from "./SignOff";
import { DANA, renderAs, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function signOffAsDana() {
  renderAs(DANA, <SignOff claimId="CLM-1003" payout={3750} limit={1000} />);
  fireEvent.click(screen.getByRole("button", { name: "Sign off $3,750.00" }));
}

it("signs off as the signed-in handler, with their access token", async () => {
  const fetchMock = stubApi({
    "POST /api/claims/CLM-1003/sign-off": { status: "decided" },
  });
  signOffAsDana();
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith("/api/claims/CLM-1003/sign-off", {
      method: "POST",
      body: undefined,
      headers: { Authorization: "Bearer dana-token" },
    });
  });
});

it("shows why a sign-off was refused", async () => {
  stubApi({
    "POST /api/claims/CLM-1003/sign-off": new Response(
      JSON.stringify({ detail: "Claim CLM-1003 is decided" }),
      { status: 409 },
    ),
  });
  signOffAsDana();
  expect(await screen.findByText("Claim CLM-1003 is decided")).toBeDefined();
});
