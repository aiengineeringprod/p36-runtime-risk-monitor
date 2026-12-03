import { actionLabel, arcOffset, gaugeFraction, needleAngle, riskLevel } from "./logic";
import type { Action, DetectorContribution } from "./types";

const ARC_LENGTH = 251.3; // half circle of radius 80

/** A semicircle gauge. The arc and needle animate; reduced-motion users get the final state at once. */
export function RiskGauge({ score, action }: { score: number; action: Action }) {
  const tone = riskLevel(score);
  const angle = needleAngle(score);
  return (
    <figure className={`gauge gauge-${tone}`} role="img" aria-label={`Risk score ${score.toFixed(1)} of 100, action ${actionLabel(action)}`}>
      <svg viewBox="0 0 200 120" aria-hidden="true">
        <path className="gauge-track" d="M 20 100 A 80 80 0 0 1 180 100" pathLength={ARC_LENGTH} />
        <path className="gauge-arc" d="M 20 100 A 80 80 0 0 1 180 100" pathLength={ARC_LENGTH}
          strokeDasharray={ARC_LENGTH} strokeDashoffset={arcOffset(score, ARC_LENGTH)} />
        <g transform={`rotate(${angle} 100 100)`} className="gauge-needle">
          <line x1="100" y1="100" x2="100" y2="34" />
          <circle cx="100" cy="100" r="5" />
        </g>
      </svg>
      <figcaption>
        <strong className="gauge-value">{score.toFixed(1)}</strong>
        <span>of 100 · {tone} · {Math.round(gaugeFraction(score) * 100)}% of scale</span>
      </figcaption>
    </figure>
  );
}

export function BreakdownBars({ items }: { items: DetectorContribution[] }) {
  if (items.length === 0) return <p className="muted">No detectors have run yet.</p>;
  return (
    <ul className="breakdown" aria-label="Detector contributions">
      {items.map((item) => (
        <li key={item.detector}>
          <div className="breakdown-head"><code>{item.detector}</code><span>{item.contribution.toFixed(2)}</span></div>
          <div className="bar" role="presentation"><span style={{ width: `${Math.round(item.contribution * 100)}%` }} /></div>
          <small>score {item.score.toFixed(2)} x weight {item.weight.toFixed(2)} · {item.findings} finding(s)</small>
        </li>
      ))}
    </ul>
  );
}
