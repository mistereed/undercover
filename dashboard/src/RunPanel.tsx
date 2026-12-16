import { useState } from "react";
import type { SubmitEvent } from "react";
import { postJson } from "./api";
import type { DispatchDetail, Run, RunSummary } from "./api";
import { Button } from "./Button";
import { DataTable } from "./DataTable";
import {
  cost,
  dateTime,
  decisionLabel,
  duration,
  money,
  reasonFor,
} from "./format";
import { usePolling } from "./hooks";
import { Alert, Empty, Loading, NotResponding } from "./Notice";
import { RunLabel, StateLabel } from "./StateLabel";

function progress(run: Run): string {
  if (run.status === "running") return "The claim agents are working.";
  if (run.status === "stopped")
    return "It stopped before it finished. The next dispatch carries on its claims.";
  return `Finished ${dateTime(run.finished_at ?? run.started_at)}.`;
}

function Summary({ summary }: Readonly<{ summary: RunSummary }>) {
  return (
    <>
      <h4>Summary</h4>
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
        <RunLabel status={run.status} /> Started {dateTime(run.started_at)} with
        up to {run.n} claim {run.n === 1 ? "agent" : "agents"} at once.{" "}
        {progress(run)}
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
      {run.status !== "running" && <Summary summary={detail.summary} />}
      {claims.length === 0 ? (
        <Empty>There were no claims to work.</Empty>
      ) : (
        <DataTable
          label="Claims in this dispatch"
          rows={claims}
          rowKey={(claim) => claim.claim_id}
          columns={[
            {
              head: "Claim",
              width: "16%",
              cell: (claim) => (
                <a className="mono" href={`#/claims/${claim.claim_id}`}>
                  {claim.claim_id}
                </a>
              ),
            },
            {
              head: "Customer",
              width: "28%",
              cell: (claim) => claim.customer_name,
            },
            {
              head: "State",
              width: "24%",
              cell: (claim) => <StateLabel status={claim.status} />,
            },
            {
              head: "Decision",
              width: "16%",
              cell: (claim) => claim.decision && decisionLabel(claim.decision),
            },
            {
              head: "Payout",
              width: "16%",
              number: true,
              cell: (claim) => claim.payout !== null && money(claim.payout),
            },
          ]}
        />
      )}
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
    <section className="panel">
      <h3>Start a dispatch</h3>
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
        <Button type="submit" disabled={sending || running}>
          Start dispatch
        </Button>
      </form>
      {error && <Alert>{error}</Alert>}
    </section>
  );
}

export function RunPanel() {
  const { data, failed } = usePolling<DispatchDetail | null>(
    "/api/dispatches/latest",
    2000,
  );

  return (
    <>
      <StartDispatch running={data?.run.status === "running"} />
      <section className="panel">
        <h3>The latest dispatch</h3>
        {failed && <NotResponding />}
        {data === undefined && <Loading what="the latest dispatch" />}
        {data === null && (
          <Empty>
            <strong>No dispatches yet.</strong> Choose how many claim agents
            work at once, then start one.
          </Empty>
        )}
        {data && <Dispatch detail={data} />}
      </section>
    </>
  );
}
