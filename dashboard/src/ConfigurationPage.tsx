import type { Version, VersionDetail, VersionSummary } from "./api";
import { DataTable } from "./DataTable";
import { DiffView } from "./DiffView";
import {
  cost,
  dateTime,
  duration,
  grade,
  modelLabel,
  percent,
  VERSION_STATES,
} from "./format";
import { usePolling } from "./hooks";
import { Empty, Loading, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import { StatusBadge } from "./StatusBadge";

const REFRESH_MS = 5000;

export function VersionBadge({ state }: Readonly<{ state: Version["state"] }>) {
  const { tone, label } = VERSION_STATES[state];
  return <StatusBadge tone={tone}>{label}</StatusBadge>;
}

function approval(version: Version): string {
  return version.approved_by
    ? `By ${version.approved_by}, ${dateTime(version.created_at)}`
    : dateTime(version.created_at);
}

function About({ version }: Readonly<{ version: Version }>) {
  return (
    <dl className="facts">
      <dt>Model</dt>
      <dd>{modelLabel(version)}</dd>
      <dt>Why</dt>
      <dd>{version.reason}</dd>
      <dt>Proposed by</dt>
      <dd>{version.proposed_by}</dd>
      <dt>{version.approved_by ? "Approved" : "Made"}</dt>
      <dd>{approval(version)}</dd>
    </dl>
  );
}

function Instructions({ version }: Readonly<{ version: Version }>) {
  return (
    <details>
      <summary>The instructions in full</summary>
      <pre className="instructions">{version.instructions}</pre>
    </details>
  );
}

function Versions({ versions }: Readonly<{ versions: VersionSummary[] }>) {
  return (
    <DataTable
      label="Versions"
      rows={versions}
      rowKey={(v) => v.version}
      columns={[
        {
          head: "Version",
          cell: (v) => (
            <a href={`#/configuration/${String(v.version)}`}>
              Version {v.version}
            </a>
          ),
        },
        { head: "State", cell: (v) => <VersionBadge state={v.state} /> },
        { head: "Model", cell: modelLabel },
        { head: "Proposed by", cell: (v) => v.proposed_by },
        {
          head: "Held-out runs",
          number: true,
          cell: (v) => v.held_out?.runs ?? "No held-out runs yet",
        },
        {
          head: "Accuracy",
          number: true,
          cell: (v) => v.held_out && percent(v.held_out.accuracy),
        },
        {
          head: "Grade, of 3",
          number: true,
          cell: (v) => v.held_out && grade(v.held_out.grade),
        },
        {
          head: "Cost per claim",
          number: true,
          cell: (v) => v.held_out && cost(v.held_out.cost_per_claim),
        },
        {
          head: "Time per claim",
          number: true,
          cell: (v) => v.held_out && duration(v.held_out.seconds_per_claim),
        },
      ]}
    />
  );
}

export function ConfigurationPage() {
  const { data, failed } = usePolling<VersionSummary[]>(
    "/api/configurations",
    REFRESH_MS,
  );
  const current = data?.find((v) => v.state === "current");
  return (
    <>
      <PageHeader title="Configuration">
        What the claim agent works from: its instructions, model and reasoning
        effort, kept in versions. Every dispatch uses the current version.
      </PageHeader>
      {failed && <NotResponding />}
      {data === undefined && <Loading what="the versions" />}
      {current && (
        <section className="panel">
          <div className="claim-title">
            <h3>Version {current.version}</h3>
            <VersionBadge state={current.state} />
          </div>
          <About version={current} />
          <Instructions version={current} />
        </section>
      )}
      {data && (
        <section className="panel">
          <h3>Every version</h3>
          <p className="muted">
            The scores are averages over the evaluations that improvement rounds
            ran on all 25 held-out claims. Open a version to see what it
            changed.
          </p>
          <Versions versions={data} />
        </section>
      )}
    </>
  );
}

function Change({ detail }: Readonly<{ detail: VersionDetail }>) {
  const { version, before, changes } = detail;
  if (!before)
    return (
      <Empty>
        This is the first version, so there&apos;s nothing to compare it with.
      </Empty>
    );
  return (
    <>
      <dl className="facts">
        <dt>Model before</dt>
        <dd>{modelLabel(before)}</dd>
        <dt>Model after</dt>
        <dd>{modelLabel(version)}</dd>
      </dl>
      <DiffView label="Change to the instructions" lines={changes} />
    </>
  );
}

export function VersionPage({ version }: Readonly<{ version: string }>) {
  const { data, failed } = usePolling<VersionDetail>(
    `/api/configurations/${version}`,
    REFRESH_MS,
  );
  return (
    <>
      <PageHeader
        title={`Version ${version}`}
        status={data && <VersionBadge state={data.version.state} />}
      >
        One version of the claim agent&apos;s configuration.{" "}
        <a href="#/configuration">See every version</a>
      </PageHeader>
      {data === undefined &&
        (failed ? <NotResponding /> : <Loading what={`version ${version}`} />)}
      {data && (
        <>
          <section className="panel">
            <h3>About this version</h3>
            <About version={data.version} />
            <Instructions version={data.version} />
          </section>
          <section className="panel">
            <h3>
              {data.before
                ? `What changed from version ${String(data.before.version)}`
                : "What changed"}
            </h3>
            <Change detail={data} />
          </section>
        </>
      )}
    </>
  );
}
