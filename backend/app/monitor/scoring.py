"""Explainable scoring. Each detector contributes weight * score; contributions combine as
independent evidence: risk = 100 * (1 - product(1 - contribution)). Thresholds map risk to an action.
"""

from collections.abc import Iterable

from ..contracts import Action, DetectorContribution, Severity


def severity_for(score: float) -> Severity:
    if score >= 0.85:
        return "critical"
    if score >= 0.6:
        return "high"
    if score >= 0.4:
        return "medium"
    if score >= 0.2:
        return "low"
    return "info"


def combine(contributions: Iterable[float]) -> float:
    remaining = 1.0
    for value in contributions:
        remaining *= 1.0 - min(1.0, max(0.0, value))
    return round(100.0 * (1.0 - remaining), 1)


def action_for(risk: float, review_at: float, halt_at: float) -> Action:
    if risk >= halt_at:
        return "halt"
    if risk >= review_at:
        return "review"
    return "continue"


def risk_level(risk: float) -> str:
    if risk >= 70:
        return "critical"
    if risk >= 40:
        return "elevated"
    if risk >= 15:
        return "guarded"
    return "low"


def contribution(detector: str, score: float, weight: float, findings: int) -> DetectorContribution:
    return DetectorContribution(
        detector=detector,
        score=round(score, 3),
        weight=weight,
        contribution=round(weight * score, 3),
        findings=findings,
    )
