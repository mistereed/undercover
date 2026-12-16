import { useState } from "react";
import type { SubmitEvent } from "react";
import { signIn } from "./auth";
import { reasonFor } from "./format";

export function SignIn() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSending(true);
    setError("");
    signIn(email, password)
      .catch((e: unknown) => {
        setError(reasonFor(e, "The sign-in failed. Try again."));
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <main className="sign-in">
      <section className="panel">
        <h1>UnderCover</h1>
        <p className="tagline">Claims desk</p>
        <h2>Sign in</h2>
        <form onSubmit={submit}>
          <label>
            Email address
            <input
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
              }}
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
              }}
            />
          </label>
          <button type="submit" disabled={sending}>
            Sign in
          </button>
        </form>
        {error && (
          <p className="alert" role="alert">
            {error}
          </p>
        )}
      </section>
    </main>
  );
}
