import { useState } from "react";
import { postJson } from "./api";
import type { Round } from "./api";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { cost, dateTime, money } from "./format";
import { useHandler } from "./handler";
import { Empty } from "./Notice";
import { CLOSED, progressOf, STAGES, stepOf, STEPS } from "./rounds";
import { StatusBadge } from "./StatusBadge";

function stepClass(round: Round, index: number): string {
  if (round.stage === "finished") return "done";
  if (round.stage === "stopped")
    return index === stepOf(round) ? "ended" : "to-do";
  if (index === stepOf(round)) return "now";
  return index < stepOf(round) ? "done" : "to-do";
}

function Steps({ round }: Readonly<{ round: Round }>) {
  const steps =
    round.stage === "stopped" ? [...STEPS.slice(0, -1), "Stopped"] : STEPS;
  return (
    <ol className="round-steps" aria-label="The round's steps">
      {steps.map((step, index) => (
        <li
          key={step}
          className={stepClass(round, index)}
          aria-current={index === stepOf(round) ? "step" : undefined}
        >
          {step}
        </li>
      ))}
    </ol>
  );
}

function Progress({ round }: Readonly<{ round: Round }>) {
  const { tone, label } = STAGES[round.stage];
  return (
    <>
      <div className="claim-title">
        <h3>Round {round.round_id}</h3>
        <StatusBadge tone={tone}>{label}</StatusBadge>
      </div>
      <p className="round-progress" role="status">
        {progressOf(round)}
      </p>
      <Steps round={round} />
      <dl className="figures">
        <div>
          <dt>Spent</dt>
          <dd>
            {cost(round.cost.total)} of {money(round.settings.spending_limit)}
          </dd>
        </div>
        <div>
          <dt>Improving</dt>
          <dd>Version {round.base_version}</dd>
        </div>
        <div>
          <dt>Recipe</dt>
          <dd>Version {round.recipe_version}</dd>
        </div>
        <div>
          <dt>Started</dt>
          <dd className="words">{dateTime(round.started_at)}</dd>
        </div>
        <div>
          <dt>Started by</dt>
          <dd className="words">{round.started_by}</dd>
        </div>
      </dl>
    </>
  );
}

function StartRound({ refresh }: Readonly<{ refresh: () => Promise<void> }>) {
  const [confirming, setConfirming] = useState(false);
  return (
    <>
      <Button
        onClick={() => {
          setConfirming(true);
        }}
      >
        Start round
      </Button>
      {confirming && (
        <ConfirmDialog
          title="Start a round?"
          confirm="Start round"
          onConfirm={async () => {
            await postJson("/api/rounds");
            await refresh();
          }}
          onClose={() => {
            setConfirming(false);
          }}
        >
          <p>
            The improver reads how the current version is doing, then proposes a
            change. Nothing it proposes takes effect until you approve it. The
            round can spend up to the limit in the settings.
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function StopRound({
  round,
  refresh,
}: Readonly<{ round: Round; refresh: () => Promise<void> }>) {
  const [confirming, setConfirming] = useState(false);
  return (
    <>
      <Button
        kind="danger"
        onClick={() => {
          setConfirming(true);
        }}
      >
        Stop round
      </Button>
      {confirming && (
        <ConfirmDialog
          title={`Stop round ${String(round.round_id)}?`}
          confirm="Stop round"
          danger
          onConfirm={async () => {
            await postJson(`/api/rounds/${String(round.round_id)}/stop`);
            await refresh();
          }}
          onClose={() => {
            setConfirming(false);
          }}
        >
          <p>
            {round.kept === null
              ? "It has no verdict yet, so the current version stays as it is. A stopped round can't be carried on."
              : "Its verdict stands. A stopped round can't be carried on."}
          </p>
        </ConfirmDialog>
      )}
    </>
  );
}

function RoundActions({
  round,
  refresh,
}: Readonly<{ round: Round | undefined; refresh: () => Promise<void> }>) {
  const handler = useHandler();
  if (!handler.can_approve_over_limit)
    return (
      <p className="muted notice">
        You can follow a round but not start, stop, approve or reject one. Only
        a handler who can sign off payouts over the limit can.
      </p>
    );
  if (round === undefined || CLOSED.includes(round.stage))
    return <StartRound refresh={refresh} />;
  return <StopRound round={round} refresh={refresh} />;
}

// The newest round, with where it has got to, and the way to start or stop one.
export function RoundPanel({
  round,
  refresh,
}: Readonly<{ round: Round | undefined; refresh: () => Promise<void> }>) {
  return (
    <section className="panel" aria-label="The newest round">
      {round ? (
        <Progress round={round} />
      ) : (
        <>
          <h3>No rounds yet</h3>
          <Empty>
            Start a round and the improver looks for a way to make the claim
            agent decide more like our handlers.
          </Empty>
        </>
      )}
      <div className="form-actions">
        <RoundActions round={round} refresh={refresh} />
      </div>
    </section>
  );
}
