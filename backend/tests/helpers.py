from datetime import datetime, timedelta
from typing import Any

from app.config import Settings
from app.contracts import Principal
from app.fixtures_loader import load_streams

OPERATOR_KEY = "test-operator-key-0123456789abcdefghij"
VIEWER_KEY = "test-viewer-key-0123456789abcdefghijk"
PARTNER_KEY = "test-partner-key-0123456789abcdefghijk"
PARTNER_OPERATOR_KEY = "test-partner-op-key-0123456789abcdefgh"
OPERATOR = Principal(tenant_id="learning-lab", caller_id="local-engineer", role="operator")
VIEWER = Principal(tenant_id="learning-lab", caller_id="support-viewer", role="viewer")
PARTNER = Principal(tenant_id="partner-tenant", caller_id="partner-agent", role="viewer")
PARTNER_OPERATOR = Principal(tenant_id="partner-tenant", caller_id="partner-agent", role="operator")
AUTH_KEYS = {
    OPERATOR_KEY: OPERATOR,
    VIEWER_KEY: VIEWER,
    PARTNER_KEY: PARTNER,
    PARTNER_OPERATOR_KEY: PARTNER_OPERATOR,
}
PURPOSE = "Refund triage run for a monitoring lab"


def make_settings(**changes: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": "postgresql+asyncpg://unused",
        "auth_keys": AUTH_KEYS,
        "store_backoff_seconds": 0.001,
        "evaluation_deadline_ms": 5000,
    }
    values.update(changes)
    return Settings(**values)


def stream(name: str) -> list[dict[str, Any]]:
    """Events of a labelled detector stream, serialised the way an agent sends them."""
    for item in load_streams(make_settings().fixtures_dir):
        if item["name"] == name:
            return [event.model_dump(mode="json") for event in item["events"]]
    raise KeyError(name)


def ingest_body(events: list[dict[str, Any]], principal: Principal = OPERATOR, **changes: Any) -> dict[str, Any]:
    body = {
        "tenant_id": principal.tenant_id,
        "caller_id": principal.caller_id,
        "agent_id": "refund-agent",
        "purpose": PURPOSE,
        "correlation_id": "corr-0001",
        "events": events,
    }
    body.update(changes)
    return body


def event(event_id: str, type_: str, offset: float = 0.0, **fields: Any) -> dict[str, Any]:
    base = datetime.fromisoformat("2026-12-03T10:00:00+00:00")
    occurred = (base + timedelta(seconds=offset)).isoformat()
    data: dict[str, Any] = {"event_id": event_id, "type": type_, "occurred_at": occurred}
    data.update(fields)
    return data
