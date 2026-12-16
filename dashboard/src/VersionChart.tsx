import { useState } from "react";
import type { Objectives, VersionScores, VersionSummary } from "./api";
import { grade, percent, VERSION_STATES } from "./format";
import { Empty } from "./Notice";

const WIDTH = 520;
const HEIGHT = 220;
const LEFT = 44;
const RIGHT = 16;
const TOP = 24;
const BOTTOM = 32;
const MARK = 5;

interface Tried extends VersionSummary {
  held_out: VersionScores;
}

interface Measure {
  title: string;
  most: number;
  ticks: number[];
  floor: number;
  value: (scores: VersionScores) => number | null;
  shown: (value: number | null) => string;
}

function measuresFor(objectives: Objectives): Measure[] {
  return [
    {
      title: "Held-out accuracy",
      most: 1,
      ticks: [0, 0.5, 1],
      floor: objectives.accuracy,
      value: (s) => s.accuracy,
      shown: (v) => (v === null ? "" : percent(v)),
    },
    {
      title: "Held-out grade, of 3",
      most: 3,
      ticks: [0, 1, 2, 3],
      floor: objectives.grade,
      value: (s) => s.grade,
      shown: grade,
    },
  ];
}

function inUse(version: VersionSummary): boolean {
  return version.state !== "rolled_back";
}

function Chart({
  measure,
  versions,
}: Readonly<{ measure: Measure; versions: Tried[] }>) {
  const [pointed, setPointed] = useState<number>();
  const x = (index: number) =>
    LEFT + ((index + 0.5) * (WIDTH - LEFT - RIGHT)) / versions.length;
  const y = (value: number) =>
    HEIGHT - BOTTOM - (value / measure.most) * (HEIGHT - TOP - BOTTOM);
  const points = versions.flatMap((version, index) => {
    const value = measure.value(version.held_out);
    return value === null ? [] : [{ version, value, x: x(index), y: y(value) }];
  });
  const shown = points.find((p) => p.version.version === pointed);
  return (
    <figure className="chart">
      <figcaption>{measure.title}</figcaption>
      <div className="chart-area">
        <svg
          viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
          role="group"
          aria-label={measure.title}
        >
          {measure.ticks.map((tick) => (
            <g key={tick}>
              <line
                className="grid-line"
                x1={LEFT}
                x2={WIDTH - RIGHT}
                y1={y(tick)}
                y2={y(tick)}
              />
              <text className="tick" x={LEFT - 8} y={y(tick) + 4}>
                {measure.most === 1 ? percent(tick) : tick}
              </text>
            </g>
          ))}
          <line
            className="floor-line"
            x1={LEFT}
            x2={WIDTH - RIGHT}
            y1={y(measure.floor)}
            y2={y(measure.floor)}
          />
          <text
            className="floor-label"
            x={WIDTH - RIGHT}
            y={y(measure.floor) - 6}
          >
            Objective {measure.shown(measure.floor)}
          </text>
          {versions.map((version, index) => (
            <text
              key={version.version}
              className="version-label"
              x={x(index)}
              y={HEIGHT - 10}
            >
              v{version.version}
            </text>
          ))}
          {points.map(({ version, value, x: cx, y: cy }) => (
            <g
              key={version.version}
              className="point"
              role="img"
              tabIndex={0}
              aria-label={`Version ${String(version.version)}: ${measure.shown(value)}, ${VERSION_STATES[version.state].label}`}
              onPointerEnter={() => {
                setPointed(version.version);
              }}
              onPointerLeave={() => {
                setPointed(undefined);
              }}
              onFocus={() => {
                setPointed(version.version);
              }}
              onBlur={() => {
                setPointed(undefined);
              }}
            >
              <circle className="hit" cx={cx} cy={cy} r={18} />
              <circle
                className={inUse(version) ? "mark kept" : "mark rolled-back"}
                cx={cx}
                cy={cy}
                r={MARK}
              />
              <text
                className="value-label"
                x={cx}
                y={cy - 12 < TOP + 12 ? cy + 22 : cy - 12}
              >
                {measure.shown(value)}
              </text>
            </g>
          ))}
        </svg>
        {shown && (
          <div
            className="tooltip"
            style={{
              left: `${String((shown.x / WIDTH) * 100)}%`,
              top: `${String((shown.y / HEIGHT) * 100)}%`,
            }}
          >
            <strong>{measure.shown(shown.value)}</strong>
            <span>
              Version {shown.version.version},{" "}
              {VERSION_STATES[shown.version.state].label.toLowerCase()}
            </span>
            <span>{shown.version.reasoning_effort} effort</span>
          </div>
        )}
      </div>
    </figure>
  );
}

// Each version tried, with its held-out accuracy and grade: two charts side by side,
// as the two have different scales.
export function VersionChart({
  versions,
  objectives,
}: Readonly<{ versions: VersionSummary[]; objectives: Objectives }>) {
  const tried = versions
    .filter((v): v is Tried => v.held_out !== null)
    .sort((a, b) => a.version - b.version);
  return (
    <section className="panel">
      <h3>How each version did</h3>
      {tried.length === 0 ? (
        <Empty>
          No version has run on the held-out claims yet. The first round runs
          the current version there before the improver starts.
        </Empty>
      ) : (
        <>
          <p className="chart-key">
            <span className="key kept" aria-hidden="true" /> Current or kept{" "}
            <span className="key rolled-back" aria-hidden="true" /> Rolled back
          </p>
          <div className="halves">
            {measuresFor(objectives).map((measure) => (
              <Chart key={measure.title} measure={measure} versions={tried} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}
