import { useState } from "react";
import type { SubmitEvent } from "react";
import { postJson } from "./api";
import type { EvalSet, EvaluationSummary } from "./api";
import {
  cost,
  dateTime,
  duration,
  EVAL_SET_LABELS,
  grade,
  money,
  percent,
  reasonFor,
  RUN_LABELS,
  setLabel,
} from "./format";
import { usePolling } from "./hooks";
import { MOST_AT_ONCE } from "./RunPanel";

function StartEvaluation({ running }: Readonly<{ running: boolean }>) {
  const [evalSet, setEvalSet] = useState<EvalSet>("evaluation");
  const [tiny, setTiny] = useState(false);
  const [n, setN] = useState(3);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSending(true);
    setError("");
    postJson("/api/evaluations", { eval_set: evalSet, tiny, n })
      .catch((e: unknown) => {
        setError(reasonFor(e, "The evaluation didn't start."));
      })
      .finally(() => {
        setSending(false);
      });
  };

  return (
    <section className="panel">
      <h2>Start an evaluation</h2>
      <p className="muted">
        The claim agents work copies of the claims, scored against the handlers'
        decisions. The queue stays as it is.
      </p>
      <form className="start-form" onSubmit={submit}>
        <label>
          Set{" "}
          <select
            value={evalSet}
            onChange={(e) => {
              setEvalSet(e.target.value as EvalSet);
            }}
          >
            {Object.entries(EVAL_SET_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Claims{" "}
          <select
            value={tiny ? "tiny" : "all"}
            onChange={(e) => {
              setTiny(e.target.value === "tiny");
            }}
          >
            <option value="all">All 25</option>
            <option value="tiny">The tiny five</option>
          </select>
        </label>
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
          Start evaluation
        </button>
      </form>
      {error && <p className="alert">{error}</p>}
    </section>
  );
}

function Evaluations({
  evaluations,
}: Readonly<{ evaluations: EvaluationSummary[] }>) {
  if (evaluations.length === 0) return <p>No evaluations yet.</p>;
  return (
    <table aria-label="Evaluations">
      <thead>
        <tr>
          <th>Evaluation</th>
          <th>Set</th>
          <th>State</th>
          <th className="number">Decision accuracy</th>
          <th className="number">Accuracy</th>
          <th className="number">Cost of mistakes</th>
          <th className="number">Straight through</th>
          <th className="number">Grade, 0 to 3</th>
          <th className="number">Model cost per claim</th>
          <th className="number">Time per claim</th>
          <th className="number">Run time</th>
        </tr>
      </thead>
      <tbody>
        {evaluations.map(({ run, measures }) => (
          <tr key={run.run_id}>
            <td>
              <a href={`#/evaluations/${String(run.run_id)}`}>
                Evaluation {run.run_id}
              </a>
              <div className="muted">{dateTime(run.started_at)}</div>
            </td>
            <td>
              {setLabel(run)}
              <div className="muted">
                Version {run.config_version}, {run.claim_ids.length} claims, N=
                {run.n}, {run.model} ({run.reasoning_effort})
              </div>
            </td>
            <td>
              <span className={`state run-${run.status}`}>
                {RUN_LABELS[run.status]}
              </span>
            </td>
            <td className="number">{percent(measures.decision_accuracy)}</td>
            <td className="number">{percent(measures.accuracy)}</td>
            <td className="number">{money(measures.cost_of_mistakes)}</td>
            <td className="number">{percent(measures.straight_through)}</td>
            <td className="number">{grade(measures.grade)}</td>
            <td className="number">{cost(measures.model_cost_per_claim)}</td>
            <td className="number">{duration(measures.seconds_per_claim)}</td>
            <td className="number">{duration(measures.seconds)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Scoreboard() {
  const { data, failed } = usePolling<EvaluationSummary[]>(
    "/api/evaluations",
    2000,
  );
  const running = (data ?? []).some((e) => e.run.status === "running");

  return (
    <>
      <StartEvaluation running={running} />
      <section className="panel">
        <h2>Scoreboard</h2>
        {failed && <p className="alert">The backend isn't responding.</p>}
        {data && <Evaluations evaluations={data} />}
      </section>
    </>
  );
}
