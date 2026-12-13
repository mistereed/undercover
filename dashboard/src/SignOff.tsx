import { useEffect, useState } from "react";
import type { SubmitEvent } from "react";
import { getJson, postJson } from "./api";
import type { Handler } from "./api";
import { money } from "./format";

export function SignOff({
  claimId,
  payout,
}: Readonly<{ claimId: string; payout: number }>) {
  const [handlers, setHandlers] = useState<Handler[]>([]);
  const [handlerId, setHandlerId] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    void getJson<Handler[]>("/api/handlers").then((all) => {
      setHandlers(all.filter((h) => h.can_approve_over_limit));
    });
  }, []);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSending(true);
    setError("");
    postJson(`/api/claims/${claimId}/sign-off`, { handler_id: handlerId })
      .catch((e: unknown) => {
        setError(e instanceof Error ? e.message : "The sign-off failed.");
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <section className="panel sign-off">
      <h2>Sign-off needed</h2>
      <p>
        The agent approved a payout of {money(payout)}, over the $1,000.00
        limit. The payment waits until a handler signs off, and then the agent
        pays it.
      </p>
      <form onSubmit={submit}>
        <label>
          Handler{" "}
          <select
            value={handlerId}
            required
            onChange={(e) => {
              setHandlerId(e.target.value);
            }}
          >
            <option value="">Choose your name</option>
            {handlers.map((h) => (
              <option key={h.handler_id} value={h.handler_id}>
                {h.name}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={sending || handlerId === ""}>
          Sign off {money(payout)}
        </button>
      </form>
      {error && <p className="alert">{error}</p>}
    </section>
  );
}
