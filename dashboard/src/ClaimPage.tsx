import type { ClaimDetail } from "./api";
import { DataTable } from "./DataTable";
import { DecisionPanel } from "./DecisionPanel";
import { date, decisionLabel, money, words } from "./format";
import { usePolling } from "./hooks";
import { Empty, Loading, NotFound, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { SignOff } from "./SignOff";
import { StateLabel } from "./StateLabel";
import { Steps } from "./Steps";

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const { data: detail, failed } = usePolling<ClaimDetail>(
    `/api/claims/${claimId}`,
    1000,
  );

  if (detail === undefined)
    return (
      <>
        <PageHeader title={<span className="mono">{claimId}</span>}>
          <a href="#/">See the queue</a>
        </PageHeader>
        {failed ? (
          <NotFound what={claimId}>Open it from the queue.</NotFound>
        ) : (
          <Loading what="the claim" />
        )}
      </>
    );

  const { claim, policy, customer, decision, payment } = detail;
  return (
    <>
      <PageHeader
        title={<span className="mono">{claim.claim_id}</span>}
        status={<StateLabel status={detail.status} />}
      >
        One claim in full, with the agent&apos;s decision and its steps.{" "}
        <a href="#/">See the queue</a>
      </PageHeader>
      {failed && <NotResponding />}
      <section className="panel">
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
          <h3>The customer's story</h3>
          <p>{claim.story}</p>
          <DataTable
            label="Items claimed"
            rows={claim.items}
            rowKey={(item) => item.description}
            columns={[
              { head: "Item", cell: (item) => item.description },
              { head: "Category", cell: (item) => words(item.category) },
              {
                head: "Amount",
                number: true,
                cell: (item) => money(item.amount),
              },
            ]}
          />
          <h4>Documents</h4>
          {claim.documents.map((doc) => (
            <div key={doc.name} className="document">
              <h5>{doc.name}</h5>
              <p>{doc.content}</p>
            </div>
          ))}
        </section>

        <div className="stack">
          <section className="panel">
            <h3>Policy</h3>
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
            <h3>Earlier claims</h3>
            {customer.previous_claims.length === 0 ? (
              <Empty>
                None. Customer since {date(customer.customer_since)}.
              </Empty>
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
