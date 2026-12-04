import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SignOff } from "./SignOff";
import { HANDLERS, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function chooseDana() {
  render(<SignOff claimId="CLM-1003" payout={3750} />);
  await screen.findByRole("option", { name: "Dana Whitfield" });
  fireEvent.change(screen.getByRole("combobox"), {
    target: { value: "HND-01" },
  });
  fireEvent.click(
    screen.getByRole("button", { name: "Sign off and pay $3,750.00" }),
  );
}

it("lists only the handlers who can sign off", async () => {
  stubApi({ "/api/handlers": HANDLERS });
  render(<SignOff claimId="CLM-1003" payout={3750} />);
  expect(
    await screen.findByRole("option", { name: "Dana Whitfield" }),
  ).toBeDefined();
  expect(screen.queryByRole("option", { name: "Marcus Oyelaran" })).toBeNull();
  const button = screen.getByRole("button", {
    name: "Sign off and pay $3,750.00",
  });
  expect((button as HTMLButtonElement).disabled).toBe(true);
});

it("signs off as the chosen handler", async () => {
  const fetchMock = stubApi({
    "/api/handlers": HANDLERS,
    "POST /api/claims/CLM-1003/sign-off": { status: "decided" },
  });
  await chooseDana();
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/claims/CLM-1003/sign-off",
      expect.objectContaining({
        body: JSON.stringify({ handler_id: "HND-01" }),
      }),
    );
  });
});

it("shows why a sign-off was refused", async () => {
  stubApi({ "/api/handlers": HANDLERS });
  const fetchMock = vi.mocked(fetch);
  fetchMock.mockImplementation((url) =>
    Promise.resolve(
      url === "/api/handlers"
        ? new Response(JSON.stringify(HANDLERS))
        : new Response(
            JSON.stringify({ detail: "Claim CLM-1003 is decided" }),
            {
              status: 409,
            },
          ),
    ),
  );
  await chooseDana();
  expect(await screen.findByText("Claim CLM-1003 is decided")).toBeDefined();
});
