import { useState } from "react";
import { postJson } from "./api";
import type { Proposal, Round, RoundDetail } from "./api";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView } from "./DiffView";
import { useHandler } from "./handler";
import { usePolling } from "./hooks";
import { Loading, NotResponding } from "./Notice";

const WORDS = {
  change: {
    title: "Change waiting for approval",
    diff: "Proposed change to the instructions",
    approve: "Approve change",
    reject: "Reject change",
    then: "It's saved as a new version and evaluated on both labelled sets. It only becomes the current version if it passes the business's rule.",
  },
  recipe: {
    title: "Recipe waiting for approval",
    diff: "Proposed change to the recipe",
    approve: "Approve recipe",
    reject: "Reject recipe",
    then: "The improver follows the new recipe from the next round.",
  },
};

function Models({ proposal }: Readonly<{ proposal: Proposal }>) {
  const same =
    proposal.model === proposal.model_before &&
    proposal.reasoning_effort === proposal.reasoning_effort_before;
  return (
    <>
      <dt>Model before</dt>
      <dd>
        {proposal.model_before}, {proposal.reasoning_effort_before} effort
      </dd>
      <dt>Model after</dt>
      <dd>
        {proposal.model}, {proposal.reasoning_effort} effort
        {same && <span className="muted"> (the same)</span>}
      </dd>
    </>
  );
}

function Answer({
  roundId,
  kind,
  refresh,
}: Readonly<{
  roundId: number;
  kind: Proposal["kind"];
  refresh: () => Promise<void>;
}>) {
  const [answering, setAnswering] = useState<"approve" | "reject">();
  const [reason, setReason] = useState("");
  const words = WORDS[kind];
  const approved = answering === "approve";

  const send = async () => {
    await postJson(`/api/rounds/${String(roundId)}/decision`, {
      approved,
      reason: approved ? "" : reason.trim(),
    });
    await refresh();
  };

  return (
    <div className="form-actions">
      <Button
        onClick={() => {
          setAnswering("approve");
        }}
      >
        {words.approve}
      </Button>
      <Button
        kind="danger"
        onClick={() => {
          setAnswering("reject");
        }}
      >
        {words.reject}
      </Button>
      {answering && (
        <ConfirmDialog
          title={approved ? `${words.approve}?` : `${words.reject}?`}
          confirm={approved ? words.approve : words.reject}
          danger={!approved}
          ready={approved || reason.trim() !== ""}
          onConfirm={send}
          onClose={() => {
            setAnswering(undefined);
          }}
        >
          {approved ? (
            <p>{words.then}</p>
          ) : (
            <label className="long-answer">
              Why? The improver reads this and may propose something else.
              <textarea
                rows={4}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value);
                }}
              />
            </label>
          )}
        </ConfirmDialog>
      )}
    </div>
  );
}

function ProposalView({
  roundId,
  proposal,
  refresh,
}: Readonly<{
  roundId: number;
  proposal: Proposal;
  refresh: () => Promise<void>;
}>) {
  const handler = useHandler();
  const words = WORDS[proposal.kind];
  return (
    <section className="panel" aria-label={words.title}>
      <h3>{words.title}</h3>
      <dl className="facts">
        <dt>The improver&apos;s reason</dt>
        <dd>{proposal.reason}</dd>
        <dt>Changed from</dt>
        <dd>
          {proposal.kind === "recipe" ? "Recipe version" : "Version"}{" "}
          {proposal.base_version}
        </dd>
        {proposal.kind === "change" && <Models proposal={proposal} />}
      </dl>
      <DiffView label={words.diff} lines={proposal.changes} />
      {handler.can_approve_over_limit && (
        <Answer roundId={roundId} kind={proposal.kind} refresh={refresh} />
      )}
    </section>
  );
}

// The proposal a round is waiting on, read with its diff from the backend.
export function ProposalPanel({
  round,
  refresh,
}: Readonly<{ round: Round; refresh: () => Promise<void> }>) {
  const { data, failed } = usePolling<RoundDetail>(
    `/api/rounds/${String(round.round_id)}`,
    5000,
  );
  if (data === undefined)
    return failed ? <NotResponding /> : <Loading what="the proposal" />;
  if (data.proposal === null) return null;
  return (
    <ProposalView
      roundId={round.round_id}
      proposal={data.proposal}
      refresh={refresh}
    />
  );
}
