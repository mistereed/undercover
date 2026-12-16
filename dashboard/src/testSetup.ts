import { vi } from "vitest";

// Dana Whitfield is signed in for every unit test, with no call to Supabase.
// SignedIn.test.tsx signs in and out, and auth.test.ts tests the real module.
vi.mock("./auth", () => ({
  signIn: vi.fn(() => Promise.resolve()),
  signOut: vi.fn(() => Promise.resolve()),
  accessToken: vi.fn(() => Promise.resolve("dana-token")),
  onSignInChange: vi.fn((callback: (email: string | null) => void) => {
    callback("dana.whitfield@undercover.example");
    return () => undefined;
  }),
}));

// jsdom has no showModal yet.
HTMLDialogElement.prototype.showModal = function showModal() {
  this.setAttribute("open", "");
};
