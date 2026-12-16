import type { EvaluationClaim, EvaluationDetail } from "./api";
import { DataTable } from "./DataTable";
import {
  cost,
  dateTime,
  decisionLabel,
  duration,
  grade,
  money,
  percent,
  setLabel,
  yesOrNo,
} from "./format";
import { usePolling } from "./hooks";
import { Loading, NotFound, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { RunLabel, StateLabel } from "./StateLabel";
import { StatusBadge } from "./StatusBadge";

function Answer({
  decision,
  payout,
}: Readonly<{ decision: string | null; payout: number | null }>) {
  if (decision === null) return <>Not decided</>;
  return (
    <>
      {decisionLabel(decision)}
      {decision === "approve" && payout !== null && `, ${money(payout)}`}
    </>
  );
}

function Claims({ claims }: Readonly<{ claims: EvaluationClaim[] }>) {
  return (
    <DataTable
      label="Claims in this evaluation"
      rows={claims}
      rowKey={(claim) => claim.claim_id}
      rowClass={(claim) => (claim.right ? "" : "miss")}
      columns={[
        {
          head: "Copy",
          width: "12%",
          cell: (claim) => (
            <>
              <a className="mono" href={`#/claims/${claim.claim_id}`}>
                {claim.claim_id}
              </a>
              <div className="muted">{claim.customer_name}</div>
            </>
          ),
        },
        {
          head: "State",
          width: "12.5%",
          cell: (claim) => <StateLabel status={claim.status} />,
        },
        {
          head: "Handler",
          width: "9.5%",
          cell: (claim) => (
            <Answer
              decision={claim.handler_decision}
              payout={claim.handler_payout}
            />
          ),
        },
        {
          head: "Agent",
          width: "9.5%",
          cell: (claim) => (
            <Answer decision={claim.decision} payout={claim.payout} />
          ),
        },
        {
          head: "Result",
          width: "6.5%",
          cell: (claim) =>
            claim.right ? (
              "Right"
            ) : (
              <StatusBadge tone="miss-label">Miss</StatusBadge>
            ),
        },
        {
          head: "Mistake cost",
          number: true,
          width: "8%",
          cell: (claim) => money(claim.mistake_cost),
        },
        {
          head: "Grade",
          number: true,
          width: "8%",
          cell: (claim) => (
            <>
              {claim.letter && <strong>{claim.letter} </strong>}
              {grade(claim.grade)}
            </>
          ),
        },
        {
          head: "Same grounds",
          width: "8.5%",
          cell: (claim) => yesOrNo(claim.same_grounds),
        },
        {
          head: "Same section",
          width: "8%",
          cell: (claim) => yesOrNo(claim.same_section),
        },
        {
          head: "Model cost",
          number: true,
          width: "8%",
          cell: (claim) => cost(claim.model_cost),
        },
        {
          head: "Time",
          number: true,
          width: "9.5%",
          cell: (claim) => duration(claim.seconds),
        },
      ]}
    />
  );
}

function Evaluation({ detail }: Readonly<{ detail: EvaluationDetail }>) {
  const { run, measures, claims } = detail;
  return (
    <>
      <PageHeader
        title={`Evaluation ${String(run.run_id)}`}
        status={<RunLabel status={run.status} />}
      >
        The claim agent&apos;s answers beside our handlers&apos;.{" "}
        <a href="#/scoreboard">See every evaluation</a>
      </PageHeader>
      <section className="panel">
        <h3>How it did</h3>
        <p className="muted">
          {setLabel(run)}, {claims.length} claims, up to {run.n} claim agents at
          once, on version {run.config_version}, {run.model} (
          {run.reasoning_effort}). Started {dateTime(run.started_at)}. A claim
          the agent didn't decide counts as a referral.
        </p>
        <dl className="figures">
          <div>
            <dt>Decision accuracy</dt>
            <dd>{percent(measures.decision_accuracy)}</dd>
          </div>
          <div>
            <dt>Accuracy</dt>
            <dd>{percent(measures.accuracy)}</dd>
          </div>
          <div>
            <dt>Cost of mistakes</dt>
            <dd>{money(measures.cost_of_mistakes)}</dd>
          </div>
          <div>
            <dt>Straight through</dt>
            <dd>{percent(measures.straight_through)}</dd>
          </div>
          <div>
            <dt>Grade, 0 to 3</dt>
            <dd>{grade(measures.grade)}</dd>
          </div>
          <div>
            <dt>Model cost</dt>
            <dd>{cost(detail.model_cost)}</dd>
          </div>
          <div>
            <dt>Judge's cost</dt>
            <dd>{cost(detail.judge_cost)}</dd>
          </div>
          <div>
            <dt>Per claim</dt>
            <dd>
              {cost(measures.model_cost_per_claim)},{" "}
              {duration(measures.seconds_per_claim)}
            </dd>
          </div>
          <div>
            <dt>Run time</dt>
            <dd>{duration(measures.seconds)}</dd>
          </div>
        </dl>
      </section>
      <section className="panel">
        <h3>Claims</h3>
        <Claims claims={claims} />
      </section>
    </>
  );
}

export function EvaluationPage({ runId }: Readonly<{ runId: string }>) {
  const { data, failed } = usePolling<EvaluationDetail>(
    `/api/evaluations/${runId}`,
    2000,
  );
  const name = `evaluation ${runId}`;
  if (data === undefined)
    return (
      <>
        <PageHeader title={`Evaluation ${runId}`}>
          <a href="#/scoreboard">See every evaluation</a>
        </PageHeader>
        {failed ? (
          <NotFound what={name}>Open it from the Scoreboard.</NotFound>
        ) : (
          <Loading what={name} />
        )}
      </>
    );
  return (
    <>
      {failed && <NotResponding />}
      <Evaluation detail={data} />
    </>
  );
}
