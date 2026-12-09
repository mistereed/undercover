import type { Run } from "./api";
import { dateTime, TODO_LABELS } from "./format";
import { usePolling } from "./hooks";

function RunDetails({ run }: Readonly<{ run: Run }>) {
  return (
    <>
      <p className="muted">
        Started {dateTime(run.started_at)}, capped at {run.cap}{" "}
        {run.cap === 1 ? "claim" : "claims"}.{" "}
        {run.finished_at
          ? `Finished ${dateTime(run.finished_at)}.`
          : "The agent is working."}
      </p>
      {run.todos.length === 0 ? (
        <p>The agent is planning its to-do list.</p>
      ) : (
        <ul className="todos" aria-label="To-do list">
          {run.todos.map((todo) => (
            <li key={todo.text}>
              <span>{todo.text}</span>
              <span className={`state todo-${todo.status}`}>
                {TODO_LABELS[todo.status]}
              </span>
            </li>
          ))}
        </ul>
      )}
      {run.summary && (
        <>
          <h3>Summary</h3>
          <p className="run-summary">{run.summary}</p>
        </>
      )}
    </>
  );
}

export function RunPanel() {
  const { data: run, failed } = usePolling<Run | null>(
    "/api/runs/latest",
    2000,
  );

  return (
    <section className="panel">
      <h2>The agent's run</h2>
      {failed && <p className="alert">The backend isn't responding.</p>}
      {run === null && <p>No runs yet.</p>}
      {run && <RunDetails run={run} />}
    </section>
  );
}
