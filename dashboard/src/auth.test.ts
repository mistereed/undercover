import { afterEach, expect, it, vi } from "vitest";
import { accessToken, onSignInChange, signIn, signOut } from "./auth";

vi.unmock("./auth");

afterEach(() => {
  vi.unstubAllGlobals();
});

const EMAIL = "dana.whitfield@undercover.example";

function base64(value: unknown) {
  return btoa(JSON.stringify(value)).replaceAll("=", "");
}

it("signs in with Supabase, gives its access token and signs out", async () => {
  const expires = Math.floor(Date.now() / 1000) + 3600;
  const token = `${base64({ alg: "ES256" })}.${base64({ exp: expires })}.c2ln`;
  const fetchMock = vi.fn((url: string) =>
    Promise.resolve(
      url.includes("/logout")
        ? new Response(null, { status: 204 })
        : new Response(
            JSON.stringify({
              access_token: token,
              token_type: "bearer",
              expires_in: 3600,
              expires_at: expires,
              refresh_token: "refresh",
              user: { id: "1", email: EMAIL },
            }),
            { headers: { "Content-Type": "application/json" } },
          ),
    ),
  );
  vi.stubGlobal("fetch", fetchMock);
  const seen: (string | null)[] = [];
  const stop = onSignInChange((email) => seen.push(email));
  expect(await accessToken()).toBeNull();
  await signIn(EMAIL, "secret");
  expect(fetchMock.mock.calls[0]?.[0]).toBe(
    "http://supabase.test/auth/v1/token?grant_type=password",
  );
  expect(await accessToken()).toBe(token);
  await signOut();
  expect(await accessToken()).toBeNull();
  stop();
  expect(seen).toContain(EMAIL);
  expect(seen.at(-1)).toBeNull();
});

it("gives Supabase's message when a sign-in fails", async () => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(
        JSON.stringify({
          code: "invalid_credentials",
          msg: "Invalid login credentials",
        }),
        { status: 400, headers: { "Content-Type": "application/json" } },
      ),
    ),
  );
  await expect(signIn(EMAIL, "wrong")).rejects.toThrow(
    "Invalid login credentials",
  );
});
