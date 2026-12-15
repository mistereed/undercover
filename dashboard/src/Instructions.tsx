import type { AgentInstructions } from "./api";
import { usePolling } from "./hooks";

export function Instructions() {
  const { data, failed } = usePolling<AgentInstructions>(
    "/api/instructions",
    30000,
  );

  return (
    <section className="panel">
      <h2>The agent's instructions</h2>
      <p className="muted">
        Read only. Each claim agent reads these at the start of its claim.
      </p>
      {failed && <p className="alert">The backend isn't responding.</p>}
      {data && (
        <>
          <h3>Working a claim</h3>
          <pre className="instructions">{data.claim}</pre>
        </>
      )}
    </section>
  );
}
