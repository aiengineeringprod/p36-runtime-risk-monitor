import type { Action, RiskLevel, Severity, StoredEvent } from "./types";

/** Mirrors backend/app/monitor/scoring.py so the gauge and the badges agree with the API. */
export function riskLevel(score: number): RiskLevel {
  if (score >= 70) return "critical";
  if (score >= 40) return "elevated";
  if (score >= 15) return "guarded";
  return "low";
}

export function actionLabel(action: Action): string {
  if (action === "halt") return "Halt run";
  if (action === "review") return "Send to review";
  return "Continue";
}

export const severityOrder: Severity[] = ["critical", "high", "medium", "low", "info"];

export function severityRank(severity: Severity): number {
  return severityOrder.indexOf(severity);
}

/** Clamps a 0-100 score to a 0-1 fraction for the gauge arc. */
export function gaugeFraction(score: number): number {
  if (!Number.isFinite(score)) return 0;
  return Math.min(1, Math.max(0, score / 100));
}

/** Needle angle on a semicircle: 0 points left (-90deg), 100 points right (+90deg). */
export function needleAngle(score: number): number {
  return -90 + gaugeFraction(score) * 180;
}

/** Stroke dash offset for an arc whose full length is `length`. */
export function arcOffset(score: number, length: number): number {
  return length * (1 - gaugeFraction(score));
}

export function formatCost(usd: number): string {
  return `$${usd.toFixed(4)}`;
}

export function topDetector(scores: Record<string, number>): { name: string; score: number } | null {
  const entries = Object.entries(scores);
  if (entries.length === 0) return null;
  const [name, score] = entries.reduce((best, current) => (current[1] > best[1] ? current : best));
  return score > 0 ? { name, score } : null;
}

export function eventHeadline(event: Pick<StoredEvent, "type" | "tool" | "decision" | "code">): string {
  switch (event.type) {
    case "tool_call":
      return `Call ${event.tool ?? "unknown tool"}`;
    case "tool_result":
      return `Result from ${event.tool ?? "tool"}`;
    case "policy_decision":
      return event.decision === "deny" ? `Denied${event.code ? `: ${event.code}` : ""}` : "Allowed";
    case "llm_call":
      return "Model call";
    default:
      return "Agent step";
  }
}

/**
 * How many feed rows are visible `elapsedMs` after a reveal started, one row per `intervalMs`.
 * Never exceeds the total.
 */
export function revealCount(total: number, elapsedMs: number, intervalMs: number): number {
  if (total <= 0) return 0;
  if (intervalMs <= 0) return total;
  return Math.min(total, Math.max(0, Math.floor(elapsedMs / intervalMs) + 1));
}

/** Ids of events that were not present in the previous snapshot (drives the enter animation). */
export function newEventIds(previous: string[], current: string[]): string[] {
  const seen = new Set(previous);
  return current.filter((id) => !seen.has(id));
}

export function shortHash(value: string | null, length = 12): string {
  return value ? value.slice(0, length) : "none";
}
