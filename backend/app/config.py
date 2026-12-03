"""Runtime configuration. Secrets arrive from the environment, never from source."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .contracts import Principal


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_keys: dict[str, Principal]
    policy_version: str = "2026-12-03.1"
    review_threshold: float = 40.0
    halt_threshold: float = 70.0
    alert_min_score: float = 0.4
    evaluation_deadline_ms: int = 250
    max_events_per_run: int = 1000
    max_events_per_request: int = 100
    max_content_chars: int = 2000
    max_body_bytes: int = 65536
    store_max_attempts: int = 3
    store_backoff_seconds: float = 0.05
    fixtures_dir: Path = field(default=Path(__file__).resolve().parents[1] / "fixtures")

    def __post_init__(self) -> None:
        if not 0 <= self.review_threshold < self.halt_threshold <= 100:
            raise ValueError("Thresholds must satisfy 0 <= review < halt <= 100")
        if self.store_max_attempts < 1:
            raise ValueError("store_max_attempts must be at least 1")

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            review_threshold=float(os.getenv("RISK_REVIEW_THRESHOLD", "40")),
            halt_threshold=float(os.getenv("RISK_HALT_THRESHOLD", "70")),
            evaluation_deadline_ms=int(os.getenv("EVALUATION_DEADLINE_MS", "250")),
        )
