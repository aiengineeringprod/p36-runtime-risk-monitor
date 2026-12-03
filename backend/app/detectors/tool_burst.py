"""Rule: more tool calls than allowed inside a sliding time window (two-pointer sweep)."""

from collections.abc import Sequence

from ..contracts import StoredEvent
from ..monitor.base import Detector, DetectorResult, Finding


class ToolBurst(Detector):
    name = "tool_burst"
    version = "1.0.0"
    signal = "rule"
    weight = 0.7
    description = "Flags more than max_calls tool calls inside any window_seconds span. Equal to max_calls is allowed."
    defaults = {"window_seconds": 10, "max_calls": 6}

    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        result = DetectorResult()
        calls = [event for event in events if event.type == "tool_call"]
        window_seconds = float(params["window_seconds"])
        limit = int(params["max_calls"])
        best: tuple[int, int, int] | None = None
        start = 0
        for end, call in enumerate(calls):
            while (call.occurred_at - calls[start].occurred_at).total_seconds() > window_seconds:
                start += 1
            count = end - start + 1
            if count <= limit:
                continue
            score = min(1.0, count / (2.0 * limit))
            for member in calls[start : end + 1]:
                result.score_event(member.event_id, score)
            if best is None or count > best[0]:
                best = (count, start, end)
        if best is not None:
            count, first, last = best
            members = calls[first : last + 1]
            score = min(1.0, count / (2.0 * limit))
            result.findings.append(
                Finding(
                    detector=self.name,
                    dedupe_key=f"burst:{members[0].event_id}",
                    score=round(score, 3),
                    title="Tool-call burst",
                    message=f"{count} tool calls within {window_seconds:g} seconds; the limit is {limit}.",
                    event_ids=tuple(member.event_id for member in members),
                    metrics={"calls": count, "window_seconds": window_seconds, "limit": limit},
                )
            )
        return result
