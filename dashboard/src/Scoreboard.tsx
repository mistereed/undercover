import { useState } from "react";
import type { SubmitEvent } from "react";
import { postJson } from "./api";
import type { EvalSet, EvaluationSummary } from "./api";
import { Button } from "./Button";
import { DataTable } from "./DataTable";
import {
  cost,
  dateTime,
  duration,
  EVAL_SET_LABELS,
  grade,
  modelLabel,
  money,
  percent,
  reasonFor,
  setLabel,
} from "./format";
import { usePolling } from "./hooks";
import { Alert, Empty, Loading, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { MOST_AT_ONCE } from "./RunPanel";
import { RunLabel } from "./StateLabel";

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
      <h3>Start an evaluation</h3>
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
        <Button type="submit" disabled={sending || running}>
          Start evaluation
        </Button>
      </form>
      {error && <Alert>{error}</Alert>}
    </section>
  );
}

function Evaluations({
  evaluations,
}: Readonly<{ evaluations: EvaluationSummary[] }>) {
  if (evaluations.length === 0)
    return (
      <Empty>
        <strong>No evaluations yet.</strong> Start one above to see how often
        the claim agent agrees with the handlers.
      </Empty>
    );
  return (
    <DataTable
      label="Evaluations"
      rows={evaluations}
      rowKey={(e) => e.run.run_id}
      columns={[
        {
          head: "Evaluation",
          width: "14.5%",
          cell: ({ run }) => (
            <>
              <a href={`#/evaluations/${String(run.run_id)}`}>
                Evaluation {run.run_id}
              </a>
              <div className="muted">{dateTime(run.started_at)}</div>
            </>
          ),
        },
        {
          head: "Set",
          width: "15.5%",
          cell: ({ run }) => (
            <>
              <div>{setLabel(run)}</div>
              <div className="muted">
                Version {run.config_version}, {run.claim_ids.length} claims,{" "}
                {run.n} at once, {modelLabel(run)}
              </div>
            </>
          ),
        },
        {
          head: "State",
          width: "7%",
          cell: ({ run }) => <RunLabel status={run.status} />,
        },
        {
          head: "Decision accuracy",
          number: true,
          width: "7%",
          cell: ({ measures }) => percent(measures.decision_accuracy),
        },
        {
          head: "Accuracy",
          number: true,
          width: "7%",
          cell: ({ measures }) => percent(measures.accuracy),
        },
        {
          head: "Cost of mistakes",
          number: true,
          width: "8%",
          cell: ({ measures }) => money(measures.cost_of_mistakes),
        },
        {
          head: "Straight through",
          number: true,
          width: "7%",
          cell: ({ measures }) => percent(measures.straight_through),
        },
        {
          head: "Grade, of 3",
          number: true,
          width: "6%",
          cell: ({ measures }) =>
            measures.grade === null ? (
              <span className="muted">–</span>
            ) : (
              grade(measures.grade)
            ),
        },
        {
          head: "Model cost per claim",
          number: true,
          width: "8%",
          cell: ({ measures }) => cost(measures.model_cost_per_claim),
        },
        {
          head: "Time per claim",
          number: true,
          width: "10%",
          cell: ({ measures }) => duration(measures.seconds_per_claim),
        },
        {
          head: "Run time",
          number: true,
          width: "10%",
          cell: ({ measures }) => duration(measures.seconds),
        },
      ]}
    />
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
      <PageHeader title="Scoreboard">
        How often the claim agent agrees with our handlers, what each claim
        costs and how long it takes.
      </PageHeader>
      {failed && <NotResponding />}
      <StartEvaluation running={running} />
      <section className="panel">
        <h3>Every evaluation</h3>
        <p className="muted">
          Decision accuracy is how often the agent chose the same decision as
          the handler. Accuracy also needs the same payout.
        </p>
        {data ? (
          <Evaluations evaluations={data} />
        ) : (
          <Loading what="the evaluations" />
        )}
      </section>
    </>
  );
}
