"""Loads the labelled detector streams and replayable scenarios from backend/fixtures.

Fixtures hold readable argument objects. The loader turns them into the same AgentEventIn
payloads a real agent sends: arguments become a SHA-256 digest and key names only.
"""

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .contracts import AgentEventIn, FixtureInfo


def _digest(arguments: dict[str, Any]) -> str:
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _event(raw: dict[str, Any], base: datetime) -> AgentEventIn:
    arguments = raw.get("args")
    payload = {
        "event_id": raw["event_id"],
        "type": raw["type"],
        "occurred_at": base + timedelta(seconds=float(raw["t"])),
        "tool": raw.get("tool"),
        "decision": raw.get("decision"),
        "code": raw.get("code"),
        "cost_usd": raw.get("cost_usd", 0.0),
        "tokens": raw.get("tokens", 0),
        "latency_ms": raw.get("latency_ms"),
        "content": raw.get("content"),
    }
    if arguments is not None:
        payload["args_sha256"] = _digest(arguments)
        payload["arg_keys"] = sorted(arguments)
    return AgentEventIn.model_validate(payload)


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_streams(fixtures_dir: Path) -> list[dict[str, Any]]:
    """Labelled per-detector streams: each has name, detector, label and parsed events."""
    raw = _load(fixtures_dir / "detector_streams.json")
    base = datetime.fromisoformat(raw["base_time"])
    return [
        {
            "name": stream["name"],
            "detector": stream["detector"],
            "label": stream["label"],
            "description": stream["description"],
            "events": [_event(item, base) for item in stream["events"]],
        }
        for stream in raw["streams"]
    ]


def load_scenarios(fixtures_dir: Path) -> list[dict[str, Any]]:
    raw = _load(fixtures_dir / "scenarios.json")
    base = datetime.fromisoformat(raw["base_time"])
    return [
        {
            "name": scenario["name"],
            "title": scenario["title"],
            "description": scenario["description"],
            "expected_action": scenario["expected_action"],
            "expected_detectors": scenario["expected_detectors"],
            "events": [_event(item, base) for item in scenario["events"]],
        }
        for scenario in raw["scenarios"]
    ]


def scenario_info(scenarios: list[dict[str, Any]]) -> list[FixtureInfo]:
    return [
        FixtureInfo(
            name=item["name"],
            title=item["title"],
            description=item["description"],
            event_count=len(item["events"]),
            expected_action=item["expected_action"],
            expected_detectors=item["expected_detectors"],
        )
        for item in scenarios
    ]
