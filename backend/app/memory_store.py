"""In-memory store with the same contract as the PostgreSQL store.

Used by unit and API tests. It also supports fault injection so tests can prove the
unknown-outcome path: a write that committed while the caller saw a timeout.
"""

import asyncio
import copy
from collections import defaultdict
from datetime import datetime
from typing import Any

from .contracts import AlertView, DomainError, RunView
from .store import IngestPlan, Planner, RunState


class MemoryStore:
    def __init__(self) -> None:
        self._runs: dict[tuple[str, str], RunState] = {}
        self._idem: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
        self._audit: list[tuple[str, dict[str, Any]]] = []
        self._locks: dict[tuple[str, str], asyncio.Lock] = defaultdict(asyncio.Lock)
        self.fail_before_write = 0
        self.fail_after_write = 0
        self.write_attempts = 0

    async def initialize(self) -> None:
        return None

    async def ready(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def mutate_run(self, tenant_id: str, run_id: str, idempotency_key: str, planner: Planner) -> Any:
        async with self._locks[(tenant_id, run_id)]:
            self.write_attempts += 1
            if self.fail_before_write > 0:
                self.fail_before_write -= 1
                raise TimeoutError("injected: store timed out before write")
            current = copy.deepcopy(self._runs.get((tenant_id, run_id)))
            idem = self._idem.get((tenant_id, idempotency_key))
            plan: IngestPlan = planner(current, copy.deepcopy(idem))
            if not plan.writes:
                return plan.result
            assert plan.run is not None
            self._runs[(tenant_id, run_id)] = plan.run
            self._idem[(tenant_id, idempotency_key)] = (plan.fingerprint or "", plan.stored_result or {})
            if plan.audit:
                self._audit.append((tenant_id, plan.audit))
            if self.fail_after_write > 0:
                self.fail_after_write -= 1
                raise TimeoutError("injected: write committed but acknowledgement was lost")
            return plan.result

    async def find_idempotent(self, tenant_id: str, idempotency_key: str) -> tuple[str, dict[str, Any]] | None:
        return self._idem.get((tenant_id, idempotency_key))

    async def get_run_state(self, tenant_id: str, run_id: str) -> RunState | None:
        state = self._runs.get((tenant_id, run_id))
        return copy.deepcopy(state) if state else None

    async def list_run_views(self, tenant_id: str, limit: int = 50) -> list[RunView]:
        views = [state.view for (tenant, _), state in self._runs.items() if tenant == tenant_id and state.view]
        return sorted(views, key=lambda view: view.updated_at, reverse=True)[:limit]

    async def list_alerts(self, tenant_id: str, run_id: str | None = None, limit: int = 100) -> list[AlertView]:
        alerts = [
            alert
            for (tenant, rid), state in self._runs.items()
            if tenant == tenant_id and (run_id is None or rid == run_id)
            for alert in state.alerts
        ]
        return sorted(alerts, key=lambda alert: alert.created_at, reverse=True)[:limit]

    async def acknowledge_alert(self, tenant_id: str, alert_id: str, caller_id: str, at: datetime) -> AlertView | None:
        for (tenant, _), state in self._runs.items():
            if tenant != tenant_id:
                continue
            for index, alert in enumerate(state.alerts):
                if alert.id == alert_id:
                    if alert.status == "open":
                        state.alerts[index] = alert.model_copy(
                            update={"status": "acknowledged", "acknowledged_by": caller_id, "acknowledged_at": at}
                        )
                    return state.alerts[index]
        return None

    async def append_audit(self, tenant_id: str, event: dict[str, Any]) -> None:
        self._audit.append((tenant_id, event))

    async def list_audit(self, tenant_id: str, caller_id: str | None, limit: int = 100) -> list[dict[str, Any]]:
        rows = [
            event
            for tenant, event in reversed(self._audit)
            if tenant == tenant_id and (caller_id is None or event.get("caller_id") == caller_id)
        ]
        return rows[:limit]


__all__ = ["MemoryStore", "DomainError"]
