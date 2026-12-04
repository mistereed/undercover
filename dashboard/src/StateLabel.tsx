import type { Status } from "./api";
import { STATUS_LABELS } from "./format";

export function StateLabel({ status }: Readonly<{ status: Status }>) {
  return (
    <span className={`state state-${status}`}>{STATUS_LABELS[status]}</span>
  );
}
