import pytest

from app.contracts import AgentEventIn
from app.monitor.base import Detector, DetectorResult, Finding
from app.monitor.evaluator import evaluate_run
from app.monitor.scoring import action_for, combine, risk_level, severity_for
from app.service import _to_stored
from tests.helpers import event


@pytest.mark.parametrize(
    ("score", "severity"),
    [
        (0.0, "info"), (0.19, "info"), (0.2, "low"), (0.4, "medium"),
        (0.6, "high"), (0.85, "critical"), (1.0, "critical"),
    ],
)
def test_severity_bands(score, severity):
    assert severity_for(score) == severity


def test_combine_is_independent_evidence_and_bounded():
    assert combine([]) == 0.0
    assert combine([0.5]) == 50.0
    assert combine([0.5, 0.5]) == 75.0
    assert combine([1.0, 0.2]) == 100.0
    assert combine([-1.0, 2.0]) == 100.0  # clamped inputs


@pytest.mark.parametrize(
    ("risk", "action"), [(0, "continue"), (39.9, "continue"), (40, "review"), (69.9, "review"), (70, "halt")]
)
def test_threshold_boundaries(risk, action):
    assert action_for(risk, review_at=40, halt_at=70) == action


def test_risk_levels_are_monotone():
    levels = [risk_level(value) for value in (0, 15, 40, 70)]
    assert levels == ["low", "guarded", "elevated", "critical"]


class _Constant(Detector):
    name = "constant"
    weight = 0.5
    defaults = {}

    def __init__(self, score: float, finding: bool = True):
        self._score = score
        self._finding = finding

    def evaluate(self, events, params):
        result = DetectorResult()
        if self._finding and events:
            result.findings.append(
                Finding("constant", "k", self._score, "t", "m", (events[0].event_id,))
            )
        return result


def _events(count: int = 1):
    return [_to_stored(AgentEventIn.model_validate(event(f"e{i}", "agent_step", i)), "r", i + 1) for i in range(count)]


def test_evaluation_breakdown_uses_weight_times_best_score():
    evaluation = evaluate_run(_events(), [_Constant(0.8)], review_at=40, halt_at=70, deadline_ms=1000)
    assert evaluation.breakdown[0].contribution == pytest.approx(0.4)
    assert evaluation.risk_score == pytest.approx(40.0)
    assert evaluation.action == "review"
    assert evaluation.summary.complete is True


def test_deadline_zero_marks_every_detector_incomplete_and_never_reports_clean():
    evaluation = evaluate_run(_events(), [_Constant(0.0, False)], review_at=40, halt_at=70, deadline_ms=0)
    assert evaluation.summary.complete is False
    assert evaluation.summary.incomplete == ["constant"]
    assert evaluation.action == "review"  # an unknown outcome is not presented as continue


def test_parameter_override_must_name_a_real_parameter():
    from app.detectors import ToolBurst

    with pytest.raises(KeyError):
        ToolBurst().params({"no_such_param": 1})
