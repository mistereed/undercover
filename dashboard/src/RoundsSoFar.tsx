import type { Recipe, Round, VersionScores } from "./api";
import { DataTable } from "./DataTable";
import { DiffView } from "./DiffView";
import { cost, dateTime, duration, grade, modelLabel, percent } from "./format";
import { Empty } from "./Notice";
import { CLOSED } from "./rounds";
import { StatusBadge } from "./StatusBadge";

function Scores({
  round,
  show,
}: Readonly<{ round: Round; show: (scores: VersionScores) => string }>) {
  const { held_out_before: before, held_out_after: after } = round;
  if (!before) return <span className="muted">–</span>;
  return (
    <span className="before-after">
      <span className="muted">{show(before)}</span>
      <span aria-hidden="true">→</span>
      <span className="spoken">, then </span>
      <span>{after ? show(after) : "–"}</span>
    </span>
  );
}

function VersionTried({ round }: Readonly<{ round: Round }>) {
  if (round.version === null || round.model === null)
    return <span className="muted">None</span>;
  return (
    <>
      <a href={`#/configuration/${String(round.version)}`}>
        Version {round.version}
      </a>
      <div className="muted">
        {modelLabel({
          model: round.model,
          reasoning_effort: round.reasoning_effort ?? "",
        })}
      </div>
      <div className="muted">{round.version_reason}</div>
    </>
  );
}

function VerdictCell({ round }: Readonly<{ round: Round }>) {
  if (round.kept !== null)
    return (
      <>
        <StatusBadge tone={round.kept ? "teal" : "crimson"}>
          {round.kept ? "Kept" : "Rolled back"}
        </StatusBadge>
        <div className="muted">{round.why}</div>
      </>
    );
  if (round.stage === "stopped")
    return (
      <>
        <StatusBadge tone="slate">Stopped</StatusBadge>
        <div className="muted">{round.note}</div>
      </>
    );
  return (
    <span className="muted">
      {CLOSED.includes(round.stage) ? "No version tried" : "Not yet"}
    </span>
  );
}

export function Rounds({ rounds }: Readonly<{ rounds: Round[] }>) {
  if (rounds.length === 0) return null;
  return (
    <section className="panel">
      <h3>Rounds so far</h3>
      <p className="muted">
        The scores are on the held-out claims: the current version&apos;s, then
        the new version&apos;s.
      </p>
      <DataTable
        label="Rounds so far"
        rows={rounds}
        rowKey={(r) => r.round_id}
        columns={[
          {
            head: "Round",
            nowrap: true,
            cell: (r) => (
              <>
                Round {r.round_id}
                <div className="muted">{dateTime(r.started_at)}</div>
                <div className="muted">Recipe version {r.recipe_version}</div>
              </>
            ),
          },
          { head: "Version tried", cell: (r) => <VersionTried round={r} /> },
          { head: "Verdict", cell: (r) => <VerdictCell round={r} /> },
          {
            head: "Accuracy",
            number: true,
            cell: (r) => <Scores round={r} show={(s) => percent(s.accuracy)} />,
          },
          {
            head: "Grade, of 3",
            number: true,
            cell: (r) => <Scores round={r} show={(s) => grade(s.grade)} />,
          },
          {
            head: "Cost per claim",
            number: true,
            cell: (r) => (
              <Scores round={r} show={(s) => cost(s.cost_per_claim)} />
            ),
          },
          {
            head: "Time per claim",
            number: true,
            cell: (r) => (
              <Scores round={r} show={(s) => duration(s.seconds_per_claim)} />
            ),
          },
          {
            head: "Round cost",
            number: true,
            cell: (r) => cost(r.cost.total),
          },
        ]}
      />
    </section>
  );
}

export function Decisions({ rounds }: Readonly<{ rounds: Round[] }>) {
  const decisions = rounds.flatMap((round) =>
    round.decisions
      .map((d, index) => ({ ...d, round: round.round_id, index }))
      .reverse(),
  );
  return (
    <section className="panel">
      <h3>Approvals and rejections</h3>
      {decisions.length === 0 ? (
        <Empty>
          Nobody has answered a proposal yet. Each answer shows here with who
          gave it and when.
        </Empty>
      ) : (
        <DataTable
          label="Approvals and rejections"
          rows={decisions}
          rowKey={(d) => `${String(d.round)} ${String(d.index)}`}
          columns={[
            {
              head: "Round",
              nowrap: true,
              cell: (d) => `Round ${String(d.round)}`,
            },
            {
              head: "Proposal",
              cell: (d) => (
                <>
                  {d.kind === "change" ? "Change" : "Recipe"}
                  <div className="muted">{d.proposal_reason}</div>
                </>
              ),
            },
            {
              head: "Answer",
              cell: (d) => (
                <>
                  <StatusBadge tone={d.approved ? "teal" : "crimson"}>
                    {d.approved ? "Approved" : "Rejected"}
                  </StatusBadge>
                  {d.reason && <div className="muted">{d.reason}</div>}
                </>
              ),
            },
            { head: "Handler", nowrap: true, cell: (d) => d.handler },
            { head: "When", nowrap: true, cell: (d) => dateTime(d.at) },
          ]}
        />
      )}
    </section>
  );
}

export function Recipes({ recipes }: Readonly<{ recipes: Recipe[] }>) {
  return (
    <section className="panel">
      <h3>The improver&apos;s recipe</h3>
      <p className="muted">
        The steps the improver follows. It may propose a better recipe at the
        end of each round, and the newest one approved is used next.
      </p>
      {recipes.map((recipe) => (
        <details key={recipe.version}>
          <summary>Recipe version {recipe.version}</summary>
          <dl className="facts">
            <dt>Why</dt>
            <dd>{recipe.reason}</dd>
            <dt>Proposed by</dt>
            <dd>{recipe.proposed_by}</dd>
            <dt>When</dt>
            <dd>
              {recipe.approved_by && `Approved by ${recipe.approved_by}, `}
              {dateTime(recipe.created_at)}
            </dd>
          </dl>
          {recipe.version > 1 && (
            <DiffView
              label={`What recipe version ${String(recipe.version)} changed`}
              lines={recipe.changes}
            />
          )}
          <pre className="instructions">{recipe.recipe}</pre>
        </details>
      ))}
    </section>
  );
}
