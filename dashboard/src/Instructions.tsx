import type { Doc } from "./api";
import { usePolling } from "./hooks";

export function Instructions() {
  const { data, failed } = usePolling<Doc>("/api/instructions", 30000);

  return (
    <section className="panel">
      <h2>The agent's instructions</h2>
      <p className="muted">
        Read only. The agent reads these at the start of each claim.
      </p>
      {failed && <p className="alert">The backend isn't responding.</p>}
      {data && <pre className="instructions">{data.text}</pre>}
    </section>
  );
}
