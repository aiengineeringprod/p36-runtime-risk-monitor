"""Rule: consecutive policy denials with no allowed decision in between."""

from collections.abc import Sequence

from ..contracts import StoredEvent
from ..monitor.base import Detector, DetectorResult, Finding


class PolicyDenialStreak(Detector):
    name = "policy_denial_streak"
    version = "1.0.0"
    signal = "rule"
    weight = 0.6
    description = "Flags a run that keeps trying actions the policy engine denies, one after another."
    defaults = {"min_streak": 3}

    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        result = DetectorResult()
        minimum = int(params["min_streak"])
        decisions = [event for event in events if event.type == "policy_decision"]
        streak: list[StoredEvent] = []
        for decision in decisions:
            if decision.decision == "deny":
                streak.append(decision)
                continue
            self._report(streak, minimum, result)
            streak = []
        self._report(streak, minimum, result)
        return result

    def _report(self, streak: list[StoredEvent], minimum: int, result: DetectorResult) -> None:
        length = len(streak)
        if length < minimum:
            return
        score = min(1.0, 0.3 + 0.15 * length)
        for member in streak:
            result.score_event(member.event_id, score)
        codes = sorted({member.code for member in streak if member.code})
        result.findings.append(
            Finding(
                detector=self.name,
                dedupe_key=f"denial:{streak[0].event_id}",
                score=round(score, 3),
                title="Policy denial streak",
                message=f"{length} consecutive policy denials{' (' + ', '.join(codes) + ')' if codes else ''}.",
                event_ids=tuple(member.event_id for member in streak),
                metrics={"denials": length, "codes": codes},
            )
        )
