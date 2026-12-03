"""Risk monitor use cases: ingest, replay, read runs, alerts and audit.

Every write goes through Store.mutate_run. The planner for an ingest:
1. refuses halted runs,
2. dedupes events by event_id (same content is a duplicate, different content is a conflict),
3. evaluates all detectors inside the deadline,
4. raises one alert per (detector, dedupe key), and halts the run at the halt threshold.
Writes are idempotent per Idempotency-Key. When a write's outcome is unknown, the service looks
up the idempotency record: a match means the write committed, so the stored result is returned.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy.exc import OperationalError

from .config import Settings
from .contracts import (
    AgentEventIn,
    AlertView,
    DetectorInfo,
    DomainError,
    IngestRequest,
    IngestResult,
    PolicySummary,
    Principal,
    ReplayRequest,
    RunView,
    StoredEvent,
)
from .fixtures_loader import load_scenarios
from .monitor.base import Detector
from .monitor.evaluator import Evaluation, evaluate_run
from .monitor.scoring import severity_for
from .privacy import redact
from .store import IngestPlan, RunState, Store
from .telemetry import (
    alerts_raised,
    detector_incomplete,
    evaluation_seconds,
    events_accepted,
    ingest_outcomes,
    run_actions,
    tracer,
)

HALT_DEDUPE = "halt"


@dataclass
class EvaluatedRun:
    events: list[StoredEvent]
    evaluation: Evaluation


def _fingerprint(run_id: str, body: IngestRequest) -> str:
    canonical = json.dumps({"run_id": run_id, "body": body.model_dump(mode="json")}, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _to_stored(raw: AgentEventIn, run_id: str, seq: int) -> StoredEvent:
    data = raw.model_dump(exclude={"content"})
    return StoredEvent(run_id=run_id, seq=seq, content=redact(raw.content), **data)


class RiskMonitorService:
    def __init__(self, settings: Settings, store: Store, detectors: list[Detector]):
        self.settings = settings
        self.store = store
        self.detectors = detectors
        self.scenarios = {item["name"]: item for item in load_scenarios(settings.fixtures_dir)}

    # ---- evaluation -------------------------------------------------------------------------

    def evaluate(self, events: list[StoredEvent]) -> Evaluation:
        with tracer.start_as_current_span("risk.evaluate") as span:
            with evaluation_seconds.time():
                evaluation = evaluate_run(
                    events,
                    self.detectors,
                    review_at=self.settings.review_threshold,
                    halt_at=self.settings.halt_threshold,
                    deadline_ms=self.settings.evaluation_deadline_ms,
                )
            span.set_attribute("risk.score", evaluation.risk_score)
            span.set_attribute("risk.action", evaluation.action)
            span.set_attribute("risk.events", len(events))
            span.set_attribute("risk.findings", len(evaluation.findings))
            for name in evaluation.summary.incomplete if evaluation.summary else []:
                detector_incomplete.labels(detector=name).inc()
        return evaluation

    # ---- ingest -----------------------------------------------------------------------------

    async def ingest(
        self, principal: Principal, run_id: str, body: IngestRequest, idempotency_key: str, request_id: str
    ) -> IngestResult:
        self._check_identity(principal, body)
        fingerprint = _fingerprint(run_id, body)

        def planner(state: RunState | None, idem: tuple[str, dict[str, Any]] | None) -> IngestPlan:
            if idem is not None:
                stored_fingerprint, stored = idem
                if stored_fingerprint != fingerprint:
                    raise DomainError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was used with a different payload")
                return IngestPlan(
                    writes=False, result=IngestResult.model_validate(stored).model_copy(update={"replayed": True})
                )
            return self._plan_ingest(state, run_id, body, principal, fingerprint, idempotency_key, request_id)

        with tracer.start_as_current_span("risk.ingest") as span:
            span.set_attribute("risk.run_id", run_id)
            span.set_attribute("risk.batch_size", len(body.events))
            result = await self._write_with_resolution(principal, run_id, idempotency_key, fingerprint, body, planner)
            span.set_attribute("risk.replayed", result.replayed)
        ingest_outcomes.labels(outcome="replayed" if result.replayed else "accepted").inc()
        return result

    async def _write_with_resolution(self, principal, run_id, key, fingerprint, body, planner) -> IngestResult:
        attempts = self.settings.store_max_attempts
        for attempt in range(1, attempts + 1):
            try:
                return await self.store.mutate_run(principal.tenant_id, run_id, key, planner)
            except (TimeoutError, OSError, OperationalError) as exc:
                # The outcome of this attempt is unknown. Ask the store whether the write committed.
                known = await self.store.find_idempotent(principal.tenant_id, key)
                if known is not None and known[0] == fingerprint:
                    ingest_outcomes.labels(outcome="resolved_unknown").inc()
                    return IngestResult.model_validate(known[1]).model_copy(update={"replayed": True})
                if attempt == attempts:
                    ingest_outcomes.labels(outcome="unknown_outcome").inc()
                    raise DomainError(
                        504, "UNKNOWN_REMOTE_OUTCOME",
                        f"Store outcome unknown after {attempts} attempts ({type(exc).__name__}); "
                        "retry with the same Idempotency-Key",
                    ) from exc
                await asyncio.sleep(self.settings.store_backoff_seconds * attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def _check_identity(self, principal: Principal, body: IngestRequest) -> None:
        if body.tenant_id != principal.tenant_id or body.caller_id != principal.caller_id:
            raise DomainError(403, "IDENTITY_MISMATCH", "Tenant and caller must match the credential")

    def _plan_ingest(
        self,
        state: RunState | None,
        run_id: str,
        body: IngestRequest,
        principal: Principal,
        fingerprint: str,
        key: str,
        request_id: str,
    ) -> IngestPlan:
        now = datetime.now(UTC)
        if state is not None and state.status == "halted":
            raise DomainError(409, "RUN_HALTED", "Run is halted by a risk threshold; no further events are accepted")
        existing = {event.event_id: event for event in state.events} if state else {}
        next_seq = max((event.seq for event in state.events), default=0) + 1 if state else 1
        new_events: list[StoredEvent] = []
        duplicates = 0
        for raw in body.events:
            if raw.event_id in existing:
                if not self._same_event(raw, run_id, existing[raw.event_id]):
                    raise DomainError(409, "EVENT_CONFLICT", f"event_id {raw.event_id} exists with different content")
                duplicates += 1
                continue
            stored = _to_stored(raw, run_id, next_seq)
            next_seq += 1
            existing[raw.event_id] = stored
            new_events.append(stored)
        all_events = (state.events if state else []) + new_events
        if len(all_events) > self.settings.max_events_per_run:
            raise DomainError(413, "RUN_EVENT_LIMIT", f"A run holds at most {self.settings.max_events_per_run} events")

        evaluation = self.evaluate(all_events)
        alert_keys = set(state.alert_keys) if state else set()
        alerts = list(state.alerts) if state else []
        new_alerts: list[AlertView] = []
        for finding in evaluation.findings:
            if finding.score < self.settings.alert_min_score:
                continue
            key_name = f"{finding.detector}|{finding.dedupe_key}"
            if key_name in alert_keys:
                continue
            alert_keys.add(key_name)
            new_alerts.append(
                AlertView(
                    id=str(uuid4()),
                    run_id=run_id,
                    detector=finding.detector,
                    severity=severity_for(finding.score),
                    score=finding.score,
                    title=finding.title,
                    message=finding.message,
                    evidence={
                        "dedupe_key": finding.dedupe_key,
                        "event_ids": list(finding.event_ids),
                        "metrics": finding.metrics,
                        "excerpts": list(finding.excerpts),
                    },
                    status="open",
                    created_at=now,
                )
            )
        if evaluation.action == "halt" and f"risk_threshold|{HALT_DEDUPE}" not in alert_keys:
            alert_keys.add(f"risk_threshold|{HALT_DEDUPE}")
            new_alerts.append(
                AlertView(
                    id=str(uuid4()),
                    run_id=run_id,
                    detector="risk_threshold",
                    severity="critical",
                    score=1.0,
                    title="Run halted by risk threshold",
                    message=(
                        f"Risk {evaluation.risk_score:.1f} reached the halt threshold "
                        f"{self.settings.halt_threshold:g}."
                    ),
                    evidence={
                        "dedupe_key": HALT_DEDUPE,
                        "event_ids": [],
                        "metrics": {
                            "risk_score": evaluation.risk_score,
                            "halt_threshold": self.settings.halt_threshold,
                        },
                        "excerpts": [],
                    },
                    status="open",
                    created_at=now,
                )
            )
        alerts.extend(new_alerts)
        halted = (state is not None and state.status == "halted") or evaluation.action == "halt"
        status = "halted" if halted else ("review" if evaluation.action == "review" else "monitoring")
        created = state.created_at if state else now
        view = RunView(
            run_id=run_id,
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            agent_id=body.agent_id,
            purpose=body.purpose,
            correlation_id=body.correlation_id,
            status=status,
            risk_score=evaluation.risk_score,
            risk_level=evaluation.risk_level,
            action=evaluation.action,
            event_count=len(all_events),
            alert_count=len(alerts),
            breakdown=evaluation.breakdown,
            evaluation=evaluation.summary,
            created_at=created,
            updated_at=now,
        )
        result = IngestResult(
            run=view, accepted=len(new_events), duplicates=duplicates, new_alerts=new_alerts, replayed=False
        )
        new_state = RunState(
            tenant_id=principal.tenant_id,
            run_id=run_id,
            caller_id=principal.caller_id,
            agent_id=body.agent_id,
            purpose=body.purpose,
            correlation_id=body.correlation_id,
            status=status,
            created_at=created,
            updated_at=now,
            events=all_events,
            alerts=alerts,
            alert_keys=alert_keys,
            view=view,
        )
        events_accepted.inc(len(new_events))
        run_actions.labels(action=evaluation.action).inc()
        for alert in new_alerts:
            alerts_raised.labels(detector=alert.detector, severity=alert.severity).inc()
        audit = {
            "id": str(uuid4()),
            "event_type": "risk.ingest",
            "created_at": now.isoformat(),
            "request_id": request_id,
            "tenant_id": principal.tenant_id,
            "caller_id": principal.caller_id,
            "run_id": run_id,
            "details": {
                "accepted": len(new_events),
                "duplicates": duplicates,
                "risk_score": evaluation.risk_score,
                "action": evaluation.action,
                "status": status,
                "new_alerts": len(new_alerts),
            },
        }
        return IngestPlan(
            writes=True,
            result=result,
            run=new_state,
            new_events=new_events,
            new_alerts=new_alerts,
            idempotency_key=key,
            fingerprint=fingerprint,
            stored_result=result.model_dump(mode="json"),
            audit=audit,
        )

    @staticmethod
    def _same_event(raw: AgentEventIn, run_id: str, stored: StoredEvent) -> bool:
        incoming = _to_stored(raw, run_id, stored.seq).model_dump(exclude={"seq", "scores", "risk"})
        recorded = stored.model_dump(exclude={"seq", "scores", "risk"})
        return incoming == recorded

    # ---- replay -----------------------------------------------------------------------------

    async def replay(
        self, principal: Principal, name: str, body: ReplayRequest, idempotency_key: str, request_id: str
    ) -> IngestResult:
        scenario = self.scenarios.get(name)
        if scenario is None:
            raise DomainError(404, "FIXTURE_NOT_FOUND", f"No fixture named {name}")
        run_id = "replay-" + hashlib.sha256(idempotency_key.encode("utf-8")).hexdigest()[:12]
        request = IngestRequest(
            tenant_id=body.tenant_id,
            caller_id=body.caller_id,
            agent_id="fixture-agent",
            purpose=f"Replay of the {name} fixture for a monitoring lab",
            correlation_id=name,
            events=[AgentEventIn.model_validate(event.model_dump()) for event in scenario["events"]],
        )
        result = await self.ingest(principal, run_id, request, idempotency_key, request_id)
        await self.store.append_audit(
            principal.tenant_id,
            {
                "id": str(uuid4()),
                "event_type": "fixture.replayed",
                "created_at": datetime.now(UTC).isoformat(),
                "request_id": request_id,
                "tenant_id": principal.tenant_id,
                "caller_id": principal.caller_id,
                "run_id": run_id,
                "details": {"fixture": name, "action": result.run.action},
            },
        )
        return result

    # ---- reads ------------------------------------------------------------------------------

    async def get_run(self, principal: Principal, run_id: str) -> RunView:
        state = await self.store.get_run_state(principal.tenant_id, run_id)
        if state is None or state.view is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that ID in this tenant")
        return state.view

    async def get_events(self, principal: Principal, run_id: str) -> list[StoredEvent]:
        state = await self.store.get_run_state(principal.tenant_id, run_id)
        if state is None:
            raise DomainError(404, "RUN_NOT_FOUND", "No run with that ID in this tenant")
        evaluation = self.evaluate(state.events)
        enriched = []
        for event in sorted(state.events, key=lambda item: item.seq):
            scores = evaluation.event_scores.get(event.event_id, {})
            enriched.append(event.model_copy(update={"scores": scores, "risk": max(scores.values(), default=0.0)}))
        return enriched

    async def list_runs(self, principal: Principal) -> list[RunView]:
        return await self.store.list_run_views(principal.tenant_id)

    async def list_alerts(self, principal: Principal, run_id: str | None = None) -> list[AlertView]:
        return await self.store.list_alerts(principal.tenant_id, run_id)

    async def acknowledge(self, principal: Principal, alert_id: str) -> AlertView:
        now = datetime.now(UTC)
        alert = await self.store.acknowledge_alert(principal.tenant_id, alert_id, principal.caller_id, now)
        if alert is None:
            raise DomainError(404, "ALERT_NOT_FOUND", "No alert with that ID in this tenant")
        await self.store.append_audit(
            principal.tenant_id,
            {
                "id": str(uuid4()),
                "event_type": "alert.acknowledged",
                "created_at": now.isoformat(),
                "request_id": "",
                "tenant_id": principal.tenant_id,
                "caller_id": principal.caller_id,
                "run_id": alert.run_id,
                "details": {"alert_id": alert_id, "detector": alert.detector, "severity": alert.severity},
            },
        )
        return alert

    async def audit(self, principal: Principal) -> list[dict[str, Any]]:
        caller = None if principal.role == "operator" else principal.caller_id
        return await self.store.list_audit(principal.tenant_id, caller)

    # ---- catalogue --------------------------------------------------------------------------

    def detector_infos(self) -> list[DetectorInfo]:
        return [
            DetectorInfo(
                name=item.name,
                version=item.version,
                signal=item.signal,  # type: ignore[arg-type]
                description=item.description,
                weight=item.weight,
                params=item.params(),
            )
            for item in self.detectors
        ]

    def policy_summary(self) -> PolicySummary:
        return PolicySummary(
            policy_version=self.settings.policy_version,
            review_threshold=self.settings.review_threshold,
            halt_threshold=self.settings.halt_threshold,
            alert_min_score=self.settings.alert_min_score,
            evaluation_deadline_ms=self.settings.evaluation_deadline_ms,
            max_events_per_run=self.settings.max_events_per_run,
            max_events_per_request=self.settings.max_events_per_request,
            max_content_chars=self.settings.max_content_chars,
            detector_weights={item.name: item.weight for item in self.detectors},
        )


__all__ = ["EvaluatedRun", "RiskMonitorService", "IngestResult"]
