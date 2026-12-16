import { useState } from "react";
import { postJson } from "./api";
import { money, reasonFor } from "./format";
import { useHandler } from "./handler";

export function SignOff({
  claimId,
  payout,
  limit,
}: Readonly<{ claimId: string; payout: number; limit: number }>) {
  const handler = useHandler();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const signOff = () => {
    setSending(true);
    setError("");
    postJson(`/api/claims/${claimId}/sign-off`)
      .catch((e: unknown) => {
        setError(reasonFor(e, "The sign-off failed."));
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <section className="panel sign-off">
      <h2>Sign-off needed</h2>
      <p>
        The agent approved a payout of {money(payout)}, over the {money(limit)}
        limit. The payment waits until a handler signs off, and then the agent
        pays it.
      </p>
      {handler.can_approve_over_limit ? (
        <button type="button" disabled={sending} onClick={signOff}>
          Sign off {money(payout)}
        </button>
      ) : (
        <p className="muted">
          You can&apos;t sign this off. Only a handler who can sign off payouts
          over the limit can.
        </p>
      )}
      {error && <p className="alert">{error}</p>}
    </section>
  );
}
