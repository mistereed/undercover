import type { ClaimSummary } from "./api";
import { date, decisionLabel, money, words } from "./format";
import { usePolling } from "./hooks";
import { RunPanel } from "./RunPanel";
import { StateLabel } from "./StateLabel";

export function Queue() {
  const { data: claims, failed } = usePolling<ClaimSummary[]>(
    "/api/claims",
    2000,
  );

  return (
    <div className="stack">
      <RunPanel />
      <section className="panel">
        <h2>Claims queue</h2>
        {failed && <p className="alert">The backend isn't responding.</p>}
        {claims === undefined ? (
          !failed && <p>Loading the queue…</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Claim</th>
                <th>Customer</th>
                <th>Type</th>
                <th>Submitted</th>
                <th className="number">Claimed</th>
                <th>State</th>
                <th>Decision</th>
                <th className="number">Payout</th>
              </tr>
            </thead>
            <tbody>
              {claims.map((claim) => (
                <tr key={claim.claim_id}>
                  <td>
                    <a className="mono" href={`#/claims/${claim.claim_id}`}>
                      {claim.claim_id}
                    </a>
                  </td>
                  <td>{claim.customer_name}</td>
                  <td>{words(claim.claim_type)}</td>
                  <td>{date(claim.submitted_on)}</td>
                  <td className="number">{money(claim.amount_claimed)}</td>
                  <td>
                    <StateLabel status={claim.status} />
                  </td>
                  <td>{claim.decision ? decisionLabel(claim.decision) : ""}</td>
                  <td className="number">
                    {claim.payout === null ? "" : money(claim.payout)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
