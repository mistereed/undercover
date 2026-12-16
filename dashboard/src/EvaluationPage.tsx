import type { EvaluationClaim, EvaluationDetail } from "./api";
import {
  cost,
  dateTime,
  decisionLabel,
  duration,
  grade,
  money,
  percent,
  RUN_LABELS,
  setLabel,
  yesOrNo,
} from "./format";
import { usePolling } from "./hooks";
import { StateLabel } from "./StateLabel";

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

function ClaimRow({ claim }: Readonly<{ claim: EvaluationClaim }>) {
  return (
    <tr className={claim.right ? "" : "miss"}>
      <td>
        <a className="mono" href={`#/claims/${claim.claim_id}`}>
          {claim.claim_id}
        </a>
        <div className="muted">{claim.customer_name}</div>
      </td>
      <td>
        <StateLabel status={claim.status} />
      </td>
      <td>
        <Answer
          decision={claim.handler_decision}
          payout={claim.handler_payout}
        />
      </td>
      <td>
        <Answer decision={claim.decision} payout={claim.payout} />
      </td>
      <td>
        {claim.right ? "Right" : <span className="state miss-label">Miss</span>}
      </td>
      <td className="number">{money(claim.mistake_cost)}</td>
      <td className="number">
        {claim.letter && <strong>{claim.letter} </strong>}
        {grade(claim.grade)}
      </td>
      <td>{yesOrNo(claim.same_grounds)}</td>
      <td>{yesOrNo(claim.same_section)}</td>
      <td className="number">{cost(claim.model_cost)}</td>
      <td className="number">{duration(claim.seconds)}</td>
    </tr>
  );
}

function Evaluation({ detail }: Readonly<{ detail: EvaluationDetail }>) {
  const { run, measures, claims } = detail;
  return (
    <>
      <section className="panel">
        <div className="claim-title">
          <h2>Evaluation {run.run_id}</h2>
          <span className={`state run-${run.status}`}>
            {RUN_LABELS[run.status]}
          </span>
        </div>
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
        <h2>Claims</h2>
        <table aria-label="Claims in this evaluation">
          <thead>
            <tr>
              <th>Copy</th>
              <th>State</th>
              <th>Handler</th>
              <th>Agent</th>
              <th>Result</th>
              <th className="number">Mistake cost</th>
              <th className="number">Grade</th>
              <th>Same grounds</th>
              <th>Same section</th>
              <th className="number">Model cost</th>
              <th className="number">Time</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((claim) => (
              <ClaimRow key={claim.claim_id} claim={claim} />
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}

export function EvaluationPage({ runId }: Readonly<{ runId: string }>) {
  const { data, failed } = usePolling<EvaluationDetail>(
    `/api/evaluations/${runId}`,
    2000,
  );
  if (data === undefined) {
    return (
      <section className="panel">
        <h2>Evaluation {runId}</h2>
        <p className={failed ? "alert" : ""}>
          {failed
            ? `Couldn't load evaluation ${runId}.`
            : "Loading the evaluation…"}
        </p>
      </section>
    );
  }
  return <Evaluation detail={data} />;
}
