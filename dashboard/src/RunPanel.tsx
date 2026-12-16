import { useState } from "react";
import type { SubmitEvent } from "react";
import { postJson } from "./api";
import type { DispatchDetail, Run, RunSummary } from "./api";
import {
  cost,
  dateTime,
  decisionLabel,
  duration,
  money,
  reasonFor,
  RUN_LABELS,
} from "./format";
import { usePolling } from "./hooks";
import { StateLabel } from "./StateLabel";

function progress(run: Run): string {
  if (run.status === "running") return "The claim agents are working.";
  if (run.status === "stopped")
    return "It stopped before it finished. The next dispatch carries on its claims.";
  return `Finished ${dateTime(run.finished_at ?? run.started_at)}.`;
}

function Summary({ summary }: Readonly<{ summary: RunSummary }>) {
  return (
    <>
      <h3>Summary</h3>
      <p>
        {summary.approved} approved, {summary.declined} declined,{" "}
        {summary.referred} referred.
      </p>
      <ul className="run-summary">
        {summary.awaiting_sign_off.map((held) => (
          <li key={held.claim_id}>
            {held.claim_id} is waiting for a sign-off of {money(held.payout)}.
          </li>
        ))}
        {summary.left_for_handler.map((claimId) => (
          <li key={claimId}>{claimId} is left for a handler.</li>
        ))}
        {summary.unfinished.map((claimId) => (
          <li key={claimId}>
            {claimId} is still in progress for the next dispatch.
          </li>
        ))}
      </ul>
    </>
  );
}

function Dispatch({ detail }: Readonly<{ detail: DispatchDetail }>) {
  const { run, claims } = detail;
  return (
    <>
      <p className="muted">
        <span className={`state run-${run.status}`}>
          {RUN_LABELS[run.status]}
        </span>{" "}
        Started {dateTime(run.started_at)} with up to {run.n} claim{" "}
        {run.n === 1 ? "agent" : "agents"} at once. {progress(run)}
      </p>
      <dl className="figures">
        <div>
          <dt>Claims</dt>
          <dd>{claims.length}</dd>
        </div>
        <div>
          <dt>Configuration</dt>
          <dd>Version {run.config_version}</dd>
        </div>
        <div>
          <dt>Model cost</dt>
          <dd>{cost(detail.model_cost)}</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd>{duration(detail.seconds)}</dd>
        </div>
      </dl>
      {claims.length === 0 ? (
        <p>There were no claims to work.</p>
      ) : (
        <table aria-label="Claims in this dispatch">
          <thead>
            <tr>
              <th>Claim</th>
              <th>Customer</th>
              <th>State</th>
              <th>Decision</th>
              <th className="number">Payout</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((claim) => (
              <tr key={claim.claim_id}>
                <td>
                  <a className="mono" href={`#/claims/${claim.claim_id}`}>
                    {claim.claim_id}
                  </a>
                </td>
                <td>{claim.customer_name}</td>
                <td>
                  <StateLabel status={claim.status} />
                </td>
                <td>{claim.decision ? decisionLabel(claim.decision) : ""}</td>
                <td className="number">
                  {claim.payout === null ? "" : money(claim.payout)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {run.status !== "running" && <Summary summary={detail.summary} />}
    </>
  );
}

export const MOST_AT_ONCE = 25;

function StartDispatch({ running }: Readonly<{ running: boolean }>) {
  const [n, setN] = useState(3);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSending(true);
    setError("");
    postJson("/api/dispatches", { n })
      .catch((e: unknown) => {
        setError(reasonFor(e, "The dispatch didn't start."));
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <>
      <form className="start-form" onSubmit={submit}>
        <label>
          Claim agents at once{" "}
          <input
            type="number"
            min={1}
            max={MOST_AT_ONCE}
            required
            value={n}
            onChange={(e) => {
              setN(e.target.valueAsNumber);
            }}
          />
        </label>
        <button type="submit" disabled={sending || running}>
          Start dispatch
        </button>
      </form>
      {error && <p className="alert">{error}</p>}
    </>
  );
}

export function RunPanel() {
  const { data, failed } = usePolling<DispatchDetail | null>(
    "/api/dispatches/latest",
    2000,
  );

  return (
    <section className="panel">
      <h2>The latest dispatch</h2>
      <StartDispatch running={data?.run.status === "running"} />
      {failed && <p className="alert">The backend isn't responding.</p>}
      {data === null && <p>No dispatches yet.</p>}
      {data && <Dispatch detail={data} />}
    </section>
  );
}
