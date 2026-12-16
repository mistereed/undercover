import type { ClaimDetail } from "./api";
import { DecisionPanel } from "./DecisionPanel";
import { date, decisionLabel, money, words } from "./format";
import { usePolling } from "./hooks";
import { SignOff } from "./SignOff";
import { StateLabel } from "./StateLabel";
import { Steps } from "./Steps";

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const { data: detail, failed } = usePolling<ClaimDetail>(
    `/api/claims/${claimId}`,
    1000,
  );

  if (detail === undefined) {
    return (
      <section className="panel">
        <h2>{claimId}</h2>
        <p className={failed ? "alert" : ""}>
          {failed ? `Couldn't load ${claimId}.` : "Loading the claim…"}
        </p>
      </section>
    );
  }

  const { claim, policy, customer, decision, payment } = detail;
  return (
    <>
      <section className="panel">
        <div className="claim-title">
          <h2 className="mono">{claim.claim_id}</h2>
          <StateLabel status={detail.status} />
        </div>
        <p className="summary">{claim.summary}</p>
        <dl className="facts">
          <dt>Customer</dt>
          <dd>{customer.name}</dd>
          <dt>Type</dt>
          <dd>{words(claim.claim_type)}</dd>
          <dt>Incident</dt>
          <dd>
            {date(claim.incident_date)}, {claim.incident_location}
          </dd>
          <dt>Submitted</dt>
          <dd>{date(claim.submitted_on)}</dd>
          <dt>Claimed</dt>
          <dd className="mono">{money(claim.amount_claimed)}</dd>
        </dl>
      </section>

      {detail.evaluation_id !== null && (
        <section className="panel">
          <p>
            This is a copy of a claim in{" "}
            <a href={`#/evaluations/${String(detail.evaluation_id)}`}>
              evaluation {detail.evaluation_id}
            </a>
            . Nobody signs off a copy, and nothing is paid for real.
          </p>
        </section>
      )}
      {detail.evaluation_id === null &&
        detail.status === "awaiting_sign_off" &&
        decision && (
          <SignOff
            claimId={claim.claim_id}
            payout={decision.payout}
            limit={decision.approval_limit}
          />
        )}
      {decision && (
        <DecisionPanel
          decision={decision}
          payment={payment}
          signOff={detail.sign_off}
        />
      )}

      <div className="columns">
        <section className="panel">
          <h2>The customer's story</h2>
          <p>{claim.story}</p>
          <table>
            <thead>
              <tr>
                <th>Item</th>
                <th>Category</th>
                <th className="number">Amount</th>
              </tr>
            </thead>
            <tbody>
              {claim.items.map((item) => (
                <tr key={item.description}>
                  <td>{item.description}</td>
                  <td>{words(item.category)}</td>
                  <td className="number">{money(item.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Documents</h3>
          {claim.documents.map((doc) => (
            <div key={doc.name} className="document">
              <h4>{doc.name}</h4>
              <p>{doc.content}</p>
            </div>
          ))}
        </section>

        <div className="stack">
          <section className="panel">
            <h2>Policy</h2>
            <dl className="facts">
              <dt>Policy</dt>
              <dd className="mono">{policy.policy_id}</dd>
              <dt>Plan</dt>
              <dd>{words(policy.plan)}</dd>
              <dt>Add-ons</dt>
              <dd>
                {policy.add_ons.length
                  ? policy.add_ons.map(words).join(", ")
                  : "None"}
              </dd>
              <dt>Bought</dt>
              <dd>{date(policy.purchased_on)}</dd>
              <dt>Trip</dt>
              <dd>
                {policy.trip.destination}, {date(policy.trip.departs_on)} to{" "}
                {date(policy.trip.returns_on)}
              </dd>
              <dt>Trip cost</dt>
              <dd className="mono">{money(policy.trip.trip_cost)}</dd>
              <dt>Travelers</dt>
              <dd>{policy.travelers.join(", ")}</dd>
            </dl>
          </section>

          <section className="panel">
            <h2>Earlier claims</h2>
            {customer.previous_claims.length === 0 ? (
              <p className="muted">
                None. Customer since {date(customer.customer_since)}.
              </p>
            ) : (
              <ul className="history">
                {customer.previous_claims.map((earlier) => (
                  <li key={earlier.claim_id}>
                    <span className="mono">{earlier.claim_id}</span>,{" "}
                    {date(earlier.filed_on)}: {earlier.summary}.{" "}
                    {decisionLabel(earlier.outcome)}
                    {earlier.amount_paid > 0 &&
                      `, ${money(earlier.amount_paid)} paid`}
                    .
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      <Steps steps={detail.steps} />
    </>
  );
}
