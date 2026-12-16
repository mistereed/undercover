import type { DiffLine } from "./api";
import { Empty } from "./Notice";

const MARKS: Record<DiffLine["kind"], string> = {
  added: "+",
  removed: "−",
  same: "",
  gap: "⋯",
};

const SPOKEN: Partial<Record<DiffLine["kind"], string>> = {
  added: "Added: ",
  removed: "Removed: ",
};

// What changed between two versions of a text, for the configuration, the recipe and
// the improver's proposals.
export function DiffView({
  label,
  lines,
}: Readonly<{ label: string; lines: DiffLine[] }>) {
  if (lines.length === 0) return <Empty>The text is the same as before.</Empty>;
  const count = (kind: DiffLine["kind"]) =>
    lines.filter((line) => line.kind === kind).length;
  const lineCount = (kind: DiffLine["kind"]) =>
    count(kind) === 1 ? "1 line" : `${String(count(kind))} lines`;
  return (
    <figure className="diff" aria-label={label}>
      <figcaption>
        <span className="diff-count added">{lineCount("added")} added</span>{" "}
        <span className="diff-count removed">
          {lineCount("removed")} removed
        </span>
      </figcaption>
      <ol>
        {lines.map((line, index) => (
          <li key={`${String(index)} ${line.text}`} className={line.kind}>
            <span className="mark" aria-hidden="true">
              {MARKS[line.kind]}
            </span>
            <span>
              {SPOKEN[line.kind] && (
                <span className="spoken">{SPOKEN[line.kind]}</span>
              )}
              {line.text}
            </span>
          </li>
        ))}
      </ol>
    </figure>
  );
}
