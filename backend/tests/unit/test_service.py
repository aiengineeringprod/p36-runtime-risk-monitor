"""Ingest pipeline behaviour against the in-memory store: idempotency, dedupe, halts, retries, unknown outcome."""

import pytest

from app.config import Settings
from app.contracts import DomainError, IngestRequest, ReplayRequest
from app.detectors import default_detectors
from app.memory_store import MemoryStore
from app.service import RiskMonitorService
from tests.helpers import OPERATOR, PARTNER, event, ingest_body, make_settings, stream

LOOP = stream("loop_detection.positive.repeated_lookup")
CLEAN = stream("loop_detection.negative.varied_lookups")
LOOPING = [event(f"lp{i}", "tool_call", i, tool="lookup_order", args_sha256="e" * 64) for i in range(8)]


def _service(store=None, **changes) -> tuple[RiskMonitorService, MemoryStore]:
    store = store or MemoryStore()
    settings: Settings = make_settings(**changes)
    return RiskMonitorService(settings, store, default_detectors()), store


def _request(events, principal=OPERATOR, **changes) -> IngestRequest:
    return IngestRequest.model_validate(ingest_body(events, principal, **changes))


async def test_first_ingest_accepts_events_and_scores_the_run():
    service, _ = _service()
    result = await service.ingest(OPERATOR, "run-1", _request(LOOP), "key-1", "req-1")
    assert result.accepted == len(LOOP) and result.duplicates == 0 and result.replayed is False
    assert result.run.event_count == len(LOOP)
    assert result.run.risk_score > 0
    assert any(alert.detector == "loop_detection" for alert in result.new_alerts)


async def test_same_key_and_body_replays_the_stored_result():
    service, _ = _service()
    first = await service.ingest(OPERATOR, "run-2", _request(CLEAN), "key-2", "req-1")
    second = await service.ingest(OPERATOR, "run-2", _request(CLEAN), "key-2", "req-2")
    assert second.replayed is True
    assert second.run.risk_score == first.run.risk_score
    assert (await service.get_run(OPERATOR, "run-2")).event_count == len(CLEAN)


async def test_same_key_with_a_different_payload_is_a_conflict():
    service, _ = _service()
    await service.ingest(OPERATOR, "run-3", _request(CLEAN), "key-3", "req-1")
    with pytest.raises(DomainError) as info:
        await service.ingest(OPERATOR, "run-3", _request(LOOP), "key-3", "req-2")
    assert info.value.code == "IDEMPOTENCY_CONFLICT"


async def test_resent_event_is_a_duplicate_and_changed_event_is_a_conflict():
    service, _ = _service()
    await service.ingest(OPERATOR, "run-4", _request(CLEAN[:2]), "key-4a", "req-1")
    again = await service.ingest(OPERATOR, "run-4", _request(CLEAN[:3]), "key-4b", "req-2")
    assert again.accepted == 1 and again.duplicates == 2
    changed = [dict(CLEAN[0], cost_usd=9.0)]
    with pytest.raises(DomainError) as info:
        await service.ingest(OPERATOR, "run-4", _request(changed), "key-4c", "req-3")
    assert info.value.code == "EVENT_CONFLICT"


async def test_alerts_are_not_raised_twice_for_the_same_evidence():
    service, _ = _service()
    first = await service.ingest(OPERATOR, "run-5", _request(LOOP), "key-5a", "req-1")
    extra = [event("tail", "agent_step", 10)]
    second = await service.ingest(OPERATOR, "run-5", _request(extra), "key-5b", "req-2")
    assert first.new_alerts and second.new_alerts == []
    assert (await service.get_run(OPERATOR, "run-5")).alert_count == len(first.new_alerts)


async def test_halt_threshold_halts_the_run_and_blocks_further_events():
    service, _ = _service(review_threshold=20.0, halt_threshold=50.0)
    result = await service.ingest(OPERATOR, "run-6", _request(LOOPING), "key-6a", "req-1")
    assert result.run.action == "halt" and result.run.status == "halted"
    assert any(alert.detector == "risk_threshold" for alert in result.new_alerts)
    with pytest.raises(DomainError) as info:
        await service.ingest(OPERATOR, "run-6", _request([event("late", "agent_step", 20)]), "key-6b", "req-2")
    assert info.value.code == "RUN_HALTED"


async def test_review_threshold_sets_review_status_without_halting():
    service, _ = _service(review_threshold=40.0, halt_threshold=95.0)
    result = await service.ingest(OPERATOR, "run-7", _request(LOOP), "key-7", "req-1")
    assert result.run.action == "review" and result.run.status == "review"


async def test_identity_must_match_the_credential():
    service, _ = _service()
    with pytest.raises(DomainError) as info:
        await service.ingest(PARTNER, "run-8", _request(CLEAN), "key-8", "req-1")
    assert info.value.code == "IDENTITY_MISMATCH"


async def test_transient_store_timeout_before_write_is_retried():
    service, store = _service()
    store.fail_before_write = 1
    result = await service.ingest(OPERATOR, "run-9", _request(CLEAN), "key-9", "req-1")
    assert result.replayed is False and store.write_attempts == 2


async def test_unknown_outcome_is_resolved_by_idempotency_record():
    service, store = _service()
    store.fail_after_write = 1  # the write commits, but the caller sees a timeout
    result = await service.ingest(OPERATOR, "run-10", _request(CLEAN), "key-10", "req-1")
    assert result.replayed is True
    assert store.write_attempts == 1  # resolved from the record, no second write
    assert (await service.get_run(OPERATOR, "run-10")).event_count == len(CLEAN)


async def test_exhausted_retries_report_unknown_remote_outcome():
    service, store = _service(store_max_attempts=2)
    store.fail_before_write = 5
    with pytest.raises(DomainError) as info:
        await service.ingest(OPERATOR, "run-11", _request(CLEAN), "key-11", "req-1")
    assert info.value.status == 504 and info.value.code == "UNKNOWN_REMOTE_OUTCOME"


async def test_run_event_limit_is_enforced():
    service, _ = _service(max_events_per_run=3)
    await service.ingest(OPERATOR, "run-12", _request(CLEAN[:3]), "key-12a", "req-1")
    with pytest.raises(DomainError) as info:
        await service.ingest(OPERATOR, "run-12", _request([event("over", "agent_step", 30)]), "key-12b", "req-2")
    assert info.value.status == 413


async def test_replay_is_deterministic_for_the_same_key_and_creates_a_run_per_key():
    service, _ = _service()

    payload = ReplayRequest(tenant_id="learning-lab", caller_id="local-engineer")
    first = await service.replay(OPERATOR, "looping-refund-agent", payload, "replay-key-1", "req-1")
    second = await service.replay(OPERATOR, "looping-refund-agent", payload, "replay-key-1", "req-2")
    assert first.run.run_id == second.run.run_id and second.replayed is True
    assert first.run.action == "halt"
    with pytest.raises(DomainError) as info:
        await service.replay(OPERATOR, "does-not-exist", payload, "replay-key-2", "req-3")
    assert info.value.code == "FIXTURE_NOT_FOUND"


async def test_acknowledging_an_alert_twice_is_safe_and_audited():
    service, store = _service()
    result = await service.ingest(OPERATOR, "run-13", _request(LOOP), "key-13", "req-1")
    alert_id = result.new_alerts[0].id
    first = await service.acknowledge(OPERATOR, alert_id)
    second = await service.acknowledge(OPERATOR, alert_id)
    assert first.status == "acknowledged" and second.acknowledged_by == OPERATOR.caller_id
    assert second.acknowledged_at == first.acknowledged_at
    events = await store.list_audit(OPERATOR.tenant_id, None)
    assert any(item["event_type"] == "alert.acknowledged" for item in events)
