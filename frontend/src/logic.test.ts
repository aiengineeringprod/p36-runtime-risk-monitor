import { describe, expect, test } from "vitest";
import {
  actionLabel, arcOffset, eventHeadline, formatCost, gaugeFraction, needleAngle, newEventIds, revealCount,
  riskLevel, severityRank, topDetector,
} from "./logic";

describe("risk tones match the backend thresholds", () => {
  test.each([
    [0, "low"], [14.9, "low"], [15, "guarded"], [39.9, "guarded"], [40, "elevated"], [69.9, "elevated"], [70, "critical"],
  ])("score %s is %s", (score, level) => {
    expect(riskLevel(score)).toBe(level);
  });

  test("actions read as plain labels", () => {
    expect(actionLabel("continue")).toBe("Continue");
    expect(actionLabel("review")).toBe("Send to review");
    expect(actionLabel("halt")).toBe("Halt run");
  });
});

describe("gauge geometry", () => {
  test("fraction is clamped and finite", () => {
    expect(gaugeFraction(-5)).toBe(0);
    expect(gaugeFraction(150)).toBe(1);
    expect(gaugeFraction(Number.NaN)).toBe(0);
    expect(gaugeFraction(50)).toBe(0.5);
  });

  test("needle sweeps from -90 to +90 degrees", () => {
    expect(needleAngle(0)).toBe(-90);
    expect(needleAngle(50)).toBe(0);
    expect(needleAngle(100)).toBe(90);
  });

  test("arc offset is the unfilled part of the stroke", () => {
    expect(arcOffset(0, 100)).toBe(100);
    expect(arcOffset(100, 100)).toBe(0);
    expect(arcOffset(25, 200)).toBeCloseTo(150);
  });
});

describe("feed and alert helpers", () => {
  test("reveal count steps one row per interval and never exceeds the total", () => {
    expect(revealCount(5, 0, 300)).toBe(1);
    expect(revealCount(5, 650, 300)).toBe(3);
    expect(revealCount(5, 99999, 300)).toBe(5);
    expect(revealCount(0, 100, 300)).toBe(0);
    expect(revealCount(4, 10, 0)).toBe(4);
  });

  test("new event ids are those absent from the previous snapshot", () => {
    expect(newEventIds(["a", "b"], ["a", "b", "c", "d"])).toEqual(["c", "d"]);
    expect(newEventIds([], ["a"])).toEqual(["a"]);
  });

  test("top detector ignores zero scores", () => {
    expect(topDetector({})).toBeNull();
    expect(topDetector({ loop_detection: 0, tool_burst: 0 })).toBeNull();
    expect(topDetector({ loop_detection: 0.65, tool_burst: 0.2 })).toEqual({ name: "loop_detection", score: 0.65 });
  });

  test("severity ranks put critical first", () => {
    expect(severityRank("critical")).toBeLessThan(severityRank("low"));
  });

  test("headlines describe policy outcomes in plain words", () => {
    expect(eventHeadline({ type: "policy_decision", tool: null, decision: "deny", code: "tool_not_allowed" })).toBe(
      "Denied: tool_not_allowed",
    );
    expect(eventHeadline({ type: "tool_call", tool: "lookup_order", decision: null, code: null })).toBe("Call lookup_order");
    expect(formatCost(0.02)).toBe("$0.0200");
  });
});
