import type { Decision, Payment, SignOffRecord } from "./api";
import { dateTime, decisionLabel, money } from "./format";

export function DecisionPanel({
  decision,
  payment,
  signOff,
}: Readonly<{
  decision: Decision;
  payment: Payment | null;
  signOff: SignOffRecord | null;
}>) {
  return (
    <section className="panel">
      <h2>The agent's decision</h2>
      <dl className="facts">
        <dt>Decision</dt>
        <dd>{decisionLabel(decision.decision)}</dd>
        <dt>Payout</dt>
        <dd className="mono">{money(decision.payout)}</dd>
        <dt>Policy section</dt>
        <dd>{decision.policy_section}</dd>
        {decision.decided_at && (
          <>
            <dt>Decided</dt>
            <dd>{dateTime(decision.decided_at)}</dd>
          </>
        )}
      </dl>
      <p className="reason">{decision.reason}</p>
      {signOff && !payment && (
        <p className="paid">
          Signed off by {signOff.signed_off_by} on{" "}
          {dateTime(signOff.signed_off_at)}. Waiting for the agent to pay it.
        </p>
      )}
      {payment && (
        <p className="paid">
          Paid {money(payment.amount)} on {dateTime(payment.paid_at)}
          {payment.signed_off_by && payment.signed_off_at && (
            <>
              , signed off by {payment.signed_off_by} on{" "}
              {dateTime(payment.signed_off_at)}
            </>
          )}
          .
        </p>
      )}
    </section>
  );
}
