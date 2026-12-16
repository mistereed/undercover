import type { ClaimSummary } from "./api";
import { DataTable } from "./DataTable";
import { date, decisionLabel, money, words } from "./format";
import { usePolling } from "./hooks";
import { Loading, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { RunPanel } from "./RunPanel";
import { StateLabel } from "./StateLabel";

function Claims({ claims }: Readonly<{ claims: ClaimSummary[] }>) {
  return (
    <DataTable
      label="Claims queue"
      rows={claims}
      rowKey={(claim) => claim.claim_id}
      columns={[
        {
          head: "Claim",
          width: "10%",
          cell: (claim) => (
            <a className="mono" href={`#/claims/${claim.claim_id}`}>
              {claim.claim_id}
            </a>
          ),
        },
        {
          head: "Customer",
          width: "16%",
          cell: (claim) => claim.customer_name,
        },
        {
          head: "Type",
          width: "16%",
          cell: (claim) => words(claim.claim_type),
        },
        {
          head: "Submitted",
          width: "12%",
          cell: (claim) => date(claim.submitted_on),
        },
        {
          head: "Claimed",
          width: "11%",
          number: true,
          cell: (claim) => money(claim.amount_claimed),
        },
        {
          head: "State",
          width: "16%",
          cell: (claim) => <StateLabel status={claim.status} />,
        },
        {
          head: "Decision",
          width: "9%",
          cell: (claim) => claim.decision && decisionLabel(claim.decision),
        },
        {
          head: "Payout",
          width: "10%",
          number: true,
          cell: (claim) => claim.payout !== null && money(claim.payout),
        },
      ]}
    />
  );
}

export function Queue() {
  const { data: claims, failed } = usePolling<ClaimSummary[]>(
    "/api/claims",
    2000,
  );

  return (
    <>
      <PageHeader title="Claims queue">
        Every claim and where it stands. Start a dispatch to have the claim
        agents work the claims that are waiting.
      </PageHeader>
      {failed && <NotResponding />}
      <RunPanel />
      <section className="panel">
        <h3>Every claim</h3>
        {claims ? <Claims claims={claims} /> : <Loading what="the queue" />}
      </section>
    </>
  );
}
