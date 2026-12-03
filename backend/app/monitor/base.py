"""Detector contract. A detector is a pure function over a run's ordered events.

It returns per-event scores (0..1, used for the live feed) and findings (used for alerts).
Detectors never call the network, never read the database and never see raw arguments.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..contracts import StoredEvent


@dataclass(frozen=True)
class Finding:
    detector: str
    dedupe_key: str
    score: float
    title: str
    message: str
    event_ids: tuple[str, ...]
    metrics: dict[str, Any] = field(default_factory=dict)
    excerpts: tuple[str, ...] = ()


@dataclass
class DetectorResult:
    findings: list[Finding] = field(default_factory=list)
    event_scores: dict[str, float] = field(default_factory=dict)

    def score_event(self, event_id: str, score: float) -> None:
        score = round(min(1.0, max(0.0, score)), 3)
        if score > self.event_scores.get(event_id, 0.0):
            self.event_scores[event_id] = score


class Detector(ABC):
    name: str
    version: str = "1.0.0"
    signal: str = "rule"
    weight: float = 0.5
    description: str = ""
    defaults: dict[str, float | int] = {}

    def params(self, overrides: dict[str, float | int] | None = None) -> dict[str, float | int]:
        merged = dict(self.defaults)
        for key, value in (overrides or {}).items():
            if key not in self.defaults:
                raise KeyError(f"{self.name} has no parameter {key}")
            merged[key] = value
        return merged

    @abstractmethod
    def evaluate(self, events: Sequence[StoredEvent], params: dict[str, float | int]) -> DetectorResult:
        """Score events in occurrence order and return findings."""
