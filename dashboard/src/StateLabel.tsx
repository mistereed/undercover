import type { RunStatus, Status } from "./api";
import { RUN_LABELS, STATUS_LABELS } from "./format";
import { StatusBadge } from "./StatusBadge";

export function StateLabel({ status }: Readonly<{ status: Status }>) {
  return (
    <StatusBadge tone={`state-${status}`}>{STATUS_LABELS[status]}</StatusBadge>
  );
}

export function RunLabel({ status }: Readonly<{ status: RunStatus }>) {
  return <StatusBadge tone={`run-${status}`}>{RUN_LABELS[status]}</StatusBadge>;
}
