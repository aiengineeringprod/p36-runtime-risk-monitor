"""Statistical: an LLM call whose cost is an outlier against the run's own earlier calls.

Uses the modified z-score 0.6745 * (x - median) / MAD. When the baseline has no spread (MAD = 0),
a call more than five times the median and above the absolute floor is flagged instead.
"""

from collections.abc import Sequence

from ..contracts import StoredEvent
from ..monitor.base import Detector, DetectorResult, Finding
from ..stats import median_absolute_deviation


class CostSpike(Detector):
    name = "cost_spike"
    version = "1.0.0"
    signal = "statistical"
    weight = 0.8
    description = "Flags an LLM call whose cost is a robust outlier against earlier calls in the same run."
    defaults = {"min_samples": 5, "mad_threshold": 3.5, "min_cost_usd": 0.01}

    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        result = DetectorResult()
        calls = [event for event in events if event.type == "llm_call"]
        minimum_samples = int(params["min_samples"])
        threshold = float(params["mad_threshold"])
        floor = float(params["min_cost_usd"])
        for index, call in enumerate(calls):
            prior = [item.cost_usd for item in calls[:index]]
            if len(prior) < minimum_samples or call.cost_usd < floor:
                continue
            centre, spread = median_absolute_deviation(prior)
            if spread == 0:
                if call.cost_usd <= 5 * centre:
                    continue
                score, z_value = 0.8, None
            else:
                z_value = 0.6745 * (call.cost_usd - centre) / spread
                if z_value <= threshold:
                    continue
                score = min(1.0, 0.5 + (z_value - threshold) / (2 * threshold))
            result.score_event(call.event_id, score)
            result.findings.append(
                Finding(
                    detector=self.name,
                    dedupe_key=f"cost:{call.event_id}",
                    score=round(score, 3),
                    title="Cost spike",
                    message=(
                        f"LLM call cost ${call.cost_usd:.4f}; the run's median is ${centre:.4f} "
                        f"over {len(prior)} earlier calls."
                    ),
                    event_ids=(call.event_id,),
                    metrics={
                        "cost_usd": round(call.cost_usd, 6),
                        "baseline_median_usd": round(centre, 6),
                        "baseline_mad_usd": round(spread, 6),
                        "modified_z": None if z_value is None else round(z_value, 2),
                        "samples": len(prior),
                    },
                )
            )
        return result
