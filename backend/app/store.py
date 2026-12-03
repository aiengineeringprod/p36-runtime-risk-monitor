"""Store contract shared by the PostgreSQL store and the in-memory test store.

The only write path is `mutate_run`. It runs a planner under a per-run lock, so a run's events,
alerts, summary, idempotency record and audit row commit together or not at all. The planner
is pure: it receives the current state and returns what should be written.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from .contracts import AlertView, RunView, StoredEvent


@dataclass
class RunState:
    tenant_id: str
    run_id: str
    caller_id: str
    agent_id: str
    purpose: str
    correlation_id: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    events: list[StoredEvent] = field(default_factory=list)
    alerts: list[AlertView] = field(default_factory=list)
    alert_keys: set[str] = field(default_factory=set)
    view: RunView | None = None


@dataclass
class IngestPlan:
    writes: bool
    result: Any
    run: RunState | None = None
    new_events: list[StoredEvent] = field(default_factory=list)
    new_alerts: list[AlertView] = field(default_factory=list)
    idempotency_key: str | None = None
    fingerprint: str | None = None
    stored_result: dict[str, Any] | None = None
    audit: dict[str, Any] | None = None


Planner = Callable[[RunState | None, tuple[str, dict[str, Any]] | None], IngestPlan]


class Store(Protocol):
    async def initialize(self) -> None: ...
    async def ready(self) -> None: ...
    async def close(self) -> None: ...
    async def mutate_run(self, tenant_id: str, run_id: str, idempotency_key: str, planner: Planner) -> Any: ...
    async def find_idempotent(self, tenant_id: str, idempotency_key: str) -> tuple[str, dict[str, Any]] | None: ...
    async def get_run_state(self, tenant_id: str, run_id: str) -> RunState | None: ...
    async def list_run_views(self, tenant_id: str, limit: int = 50) -> list[RunView]: ...
    async def list_alerts(self, tenant_id: str, run_id: str | None = None, limit: int = 100) -> list[AlertView]: ...
    async def acknowledge_alert(
        self, tenant_id: str, alert_id: str, caller_id: str, at: datetime
    ) -> AlertView | None: ...
    async def append_audit(self, tenant_id: str, event: dict[str, Any]) -> None: ...
    async def list_audit(self, tenant_id: str, caller_id: str | None, limit: int = 100) -> list[dict[str, Any]]: ...
