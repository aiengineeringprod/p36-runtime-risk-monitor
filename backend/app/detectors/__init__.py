"""Detector registry. One module per detector; the order here is the order of evaluation."""

from ..monitor.base import Detector
from .cost_spike import CostSpike
from .injection_markers import InjectionMarkers
from .loop_detection import LoopDetection
from .policy_denial_streak import PolicyDenialStreak
from .tool_burst import ToolBurst


def default_detectors() -> list[Detector]:
    return [LoopDetection(), ToolBurst(), CostSpike(), PolicyDenialStreak(), InjectionMarkers()]


__all__ = [
    "CostSpike",
    "InjectionMarkers",
    "LoopDetection",
    "PolicyDenialStreak",
    "ToolBurst",
    "default_detectors",
]
