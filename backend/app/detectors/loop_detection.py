"""Rule: the same tool with the same argument digest, repeated within a recent window of tool calls."""

from collections import defaultdict
from collections.abc import Sequence

from ..contracts import StoredEvent
from ..monitor.base import Detector, DetectorResult, Finding


class LoopDetection(Detector):
    name = "loop_detection"
    version = "1.0.0"
    signal = "rule"
    weight = 0.9
    description = "Flags one tool called again and again with an identical argument digest inside a recent window."
    defaults = {"window_calls": 20, "min_repeats": 3}

    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        result = DetectorResult()
        calls = [event for event in events if event.type == "tool_call"]
        window = calls[-int(params["window_calls"]):]
        minimum = int(params["min_repeats"])
        groups: dict[tuple[str, str], list[StoredEvent]] = defaultdict(list)
        for call in window:
            groups[(call.tool or "", call.args_sha256 or "")].append(call)
        for (tool, digest), members in groups.items():
            count = len(members)
            if count < minimum:
                continue
            score = min(1.0, 0.5 + 0.15 * (count - minimum))
            for member in members:
                result.score_event(member.event_id, score)
            result.findings.append(
                Finding(
                    detector=self.name,
                    dedupe_key=f"{tool}:{digest}",
                    score=round(score, 3),
                    title=f"Repeated call to {tool}",
                    message=(
                        f"{tool} ran {count} times with the same argument digest "
                        f"within the last {len(window)} tool calls."
                    ),
                    event_ids=tuple(member.event_id for member in members),
                    metrics={"tool": tool, "repeats": count, "args_sha256": digest, "window_calls": len(window)},
                )
            )
        return result
