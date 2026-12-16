import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { getJson } from "./api";
import type { Handler } from "./api";
import { onSignInChange, signOut } from "./auth";
import { reasonFor } from "./format";
import { HandlerContext } from "./handler";
import { SignIn } from "./SignIn";

// Shows its children to a signed-in handler, and the sign-in page to anyone else.
export function SignedIn({ children }: Readonly<{ children: ReactNode }>) {
  const [email, setEmail] = useState<string | null>();
  useEffect(() => onSignInChange(setEmail), []);

  if (email === undefined) return null;
  if (email === null) return <SignIn />;
  return <ForHandler key={email}>{children}</ForHandler>;
}

function ForHandler({ children }: Readonly<{ children: ReactNode }>) {
  const [handler, setHandler] = useState<Handler | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getJson<Handler>("/api/me")
      .then((me) => {
        if (active) setHandler(me);
      })
      .catch((e: unknown) => {
        if (active) setError(reasonFor(e, "The backend isn't responding."));
      });
    return () => {
      active = false;
    };
  }, []);

  if (handler)
    return <HandlerContext value={handler}>{children}</HandlerContext>;
  return (
    <main className="sign-in">
      <section className="panel">
        <h1>UnderCover</h1>
        {error ? (
          <>
            <p className="alert" role="alert">
              {error}
            </p>
            <p>
              <button type="button" onClick={() => void signOut()}>
                Sign out
              </button>
            </p>
          </>
        ) : (
          <p>Signing you in…</p>
        )}
      </section>
    </main>
  );
}
