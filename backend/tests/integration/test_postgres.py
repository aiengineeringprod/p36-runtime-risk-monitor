"""PostgreSQL store behaviour. Skipped unless TEST_DATABASE_URL names a database starting with p36_test."""

import uuid

import httpx
import pytest

from app.db import Store
from app.main import create_app
from tests.helpers import OPERATOR_KEY, make_settings, stream

pytestmark = pytest.mark.db


async def test_ingest_replay_and_read_round_trip_on_postgres(test_database_url):
    settings = make_settings(database_url=test_database_url)
    store = Store(test_database_url)
    app = create_app(settings, store)
    key = f"pg-replay-{uuid.uuid4().hex[:10]}"  # unique per run: the database persists between test runs
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"X-API-Key": OPERATOR_KEY}
            payload = {"tenant_id": "learning-lab", "caller_id": "local-engineer"}
            first = await client.post(
                "/api/v1/fixtures/looping-refund-agent/replay", json=payload,
                headers={**headers, "Idempotency-Key": key},
            )
            assert first.status_code == 201
            run_id = first.json()["run"]["run_id"]
            again = await client.post(
                "/api/v1/fixtures/looping-refund-agent/replay", json=payload,
                headers={**headers, "Idempotency-Key": key},
            )
            assert again.status_code == 200 and again.json()["replayed"] is True
            feed = await client.get(f"/api/v1/runs/{run_id}/events", headers=headers)
            assert len(feed.json()) == 8
            alerts = await client.get(f"/api/v1/runs/{run_id}/alerts", headers=headers)
            assert alerts.json() and all(item["status"] == "open" for item in alerts.json())
            ack = await client.post(f"/api/v1/alerts/{alerts.json()[0]['id']}/acknowledge", headers=headers)
            assert ack.json()["status"] == "acknowledged"
            audit = await client.get("/api/v1/audit", headers=headers)
            assert any(item["event_type"] == "fixture.replayed" for item in audit.json())
    assert stream("loop_detection.positive.repeated_lookup")
