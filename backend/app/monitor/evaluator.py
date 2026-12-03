"""Runs every detector over a run inside a deadline.

Deadline semantics: a detector that has not started when the deadline passes is reported as
incomplete. An incomplete evaluation is never presented as clean: the action is raised to at
least `review`, and the response says which detectors did not run.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..contracts import EvaluationSummary, StoredEvent
from .base import Detector, Finding
from .scoring import action_for, combine, contribution, risk_level


@dataclass
class Evaluation:
    findings: list[Finding] = field(default_factory=list)
    event_scores: dict[str, dict[str, float]] = field(default_factory=dict)
    breakdown: list = field(default_factory=list)
    risk_score: float = 0.0
    risk_level: str = "low"
    action: str = "continue"
    summary: EvaluationSummary | None = None


def evaluate_run(
    events: Sequence[StoredEvent],
    detectors: Sequence[Detector],
    *,
    review_at: float,
    halt_at: float,
    deadline_ms: int,
    overrides: dict[str, dict[str, float | int]] | None = None,
    clock: Callable[[], float] = time.perf_counter,
) -> Evaluation:
    started = clock()
    deadline_s = deadline_ms / 1000.0
    ordered = sorted(events, key=lambda event: (event.occurred_at, event.seq))
    evaluation = Evaluation()
    ran: list[str] = []
    incomplete: list[str] = []
    contributions = []
    for detector in detectors:
        if clock() - started >= deadline_s:
            incomplete.append(detector.name)
            continue
        result = detector.evaluate(ordered, detector.params((overrides or {}).get(detector.name)))
        ran.append(detector.name)
        evaluation.findings.extend(result.findings)
        for event_id, score in result.event_scores.items():
            evaluation.event_scores.setdefault(event_id, {})[detector.name] = score
        best = max((finding.score for finding in result.findings), default=0.0)
        contributions.append(contribution(detector.name, best, detector.weight, len(result.findings)))
    elapsed_ms = round((clock() - started) * 1000.0, 2)
    evaluation.breakdown = contributions
    evaluation.risk_score = combine(item.contribution for item in contributions)
    evaluation.risk_level = risk_level(evaluation.risk_score)
    evaluation.action = action_for(evaluation.risk_score, review_at, halt_at)
    if incomplete and evaluation.action == "continue":
        evaluation.action = "review"
    evaluation.summary = EvaluationSummary(
        complete=not incomplete,
        detectors_run=ran,
        incomplete=incomplete,
        elapsed_ms=elapsed_ms,
        deadline_ms=deadline_ms,
    )
    return evaluation
