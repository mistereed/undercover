import type { Step } from "./api";
import { time } from "./format";
import { Empty } from "./Notice";

const KIND_LABELS: Record<Step["kind"], string> = {
  message: "Agent",
  tool_call: "Tool call",
  tool_result: "Result",
};

export function Steps({ steps }: Readonly<{ steps: Step[] }>) {
  return (
    <section className="panel">
      <h3>The agent's steps</h3>
      {steps.length === 0 ? (
        <Empty>The agent hasn't worked this claim yet.</Empty>
      ) : (
        <ol className="steps">
          {steps.map((step, index) => (
            <li
              key={`${String(index)}-${step.at}`}
              className={`step step-${step.kind}`}
            >
              <span className="step-kind">{KIND_LABELS[step.kind]}</span>
              <span className="step-time mono">{time(step.at)}</span>
              <p className={step.kind === "message" ? "" : "mono"}>
                {step.text}
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
