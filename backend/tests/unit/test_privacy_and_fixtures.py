from pathlib import Path

from app.detectors import default_detectors
from app.fixtures_loader import load_scenarios, load_streams
from app.monitor.evaluator import evaluate_run
from app.privacy import excerpt, redact
from app.service import _to_stored

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_redaction_removes_emails_and_secrets():
    text = "Contact jane.doe@example.com with api_key=abc123 and token sk-ABCDEFGHIJKLMNOP"
    cleaned = redact(text)
    assert "jane.doe@example.com" not in cleaned
    assert "abc123" not in cleaned
    assert "sk-ABCDEFGHIJKLMNOP" not in cleaned
    assert "[redacted-email]" in cleaned and "[redacted-secret]" in cleaned


def test_redaction_keeps_ordinary_text_and_none():
    assert redact("Refunds take five business days.") == "Refunds take five business days."
    assert redact(None) is None


def test_excerpt_is_a_bounded_window():
    text = "a" * 300 + "MARK" + "b" * 300
    window = excerpt(text, 300, 304, width=10)
    assert "MARK" in window and len(window) < 40 and window.startswith("...") and window.endswith("...")


def test_fixture_streams_never_contain_raw_arguments():
    for stream in load_streams(FIXTURES):
        for event in stream["events"]:
            dumped = event.model_dump()
            assert "args" not in dumped
            if event.type == "tool_call":
                assert len(event.args_sha256 or "") == 64


def test_scenarios_produce_their_expected_action_and_detectors():
    for scenario in load_scenarios(FIXTURES):
        stored = [_to_stored(item, "replay", index + 1) for index, item in enumerate(scenario["events"])]
        evaluation = evaluate_run(stored, default_detectors(), review_at=40, halt_at=70, deadline_ms=5000)
        assert evaluation.action == scenario["expected_action"], scenario["name"]
        fired = sorted({finding.detector for finding in evaluation.findings})
        assert fired == sorted(scenario["expected_detectors"]), scenario["name"]


def test_scenarios_are_within_the_per_request_limit():
    for scenario in load_scenarios(FIXTURES):
        assert len(scenario["events"]) <= 100
