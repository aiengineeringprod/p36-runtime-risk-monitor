"""HTTP contract tests through the ASGI app: auth, roles, tenant scope, idempotency, errors and reads."""

from tests.helpers import OPERATOR_KEY, PARTNER_KEY, PARTNER_OPERATOR_KEY, VIEWER_KEY, event, ingest_body, stream

OP = {"X-API-Key": OPERATOR_KEY}
VIEW = {"X-API-Key": VIEWER_KEY}
PARTNER = {"X-API-Key": PARTNER_KEY}
LOOP = stream("loop_detection.positive.repeated_lookup")


def _headers(key, idem=None):
    headers = dict(key)
    if idem:
        headers["Idempotency-Key"] = idem
    return headers


async def test_health_and_readiness_are_public(memory_client):
    client, _ = memory_client
    assert (await client.get("/health/live")).json()["status"] == "alive"
    assert (await client.get("/health/ready")).json() == {"status": "ready"}


async def test_missing_or_unknown_key_is_401(memory_client):
    client, _ = memory_client
    response = await client.get("/api/v1/runs")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert (await client.get("/api/v1/runs", headers={"X-API-Key": "x" * 40})).status_code == 401


async def test_session_reports_tenant_and_role(memory_client):
    client, _ = memory_client
    body = (await client.get("/api/v1/session", headers=VIEW)).json()
    assert body == {"tenant_id": "learning-lab", "caller_id": "support-viewer", "role": "viewer"}


async def test_viewer_cannot_ingest_replay_or_acknowledge(memory_client):
    client, _ = memory_client
    ingest = await client.post("/api/v1/runs/r-v/events", json=ingest_body(LOOP), headers=_headers(VIEW, "k-v"))
    assert ingest.status_code == 403 and ingest.json()["error"]["code"] == "OPERATOR_REQUIRED"
    replay = await client.post(
        "/api/v1/fixtures/benign-support-run/replay",
        json={"tenant_id": "learning-lab", "caller_id": "support-viewer"},
        headers=_headers(VIEW, "k-r"),
    )
    assert replay.status_code == 403
    assert (await client.post("/api/v1/alerts/any/acknowledge", headers=VIEW)).status_code == 403


async def test_ingest_requires_idempotency_key(memory_client):
    client, _ = memory_client
    response = await client.post("/api/v1/runs/r-1/events", json=ingest_body(LOOP), headers=OP)
    assert response.status_code == 422


async def test_ingest_then_read_run_feed_and_alerts(memory_client):
    client, _ = memory_client
    created = await client.post(
        "/api/v1/runs/run-api-1/events", json=ingest_body(LOOP), headers=_headers(OP, "k-api-1")
    )
    assert created.status_code == 201
    payload = created.json()
    assert payload["accepted"] == len(LOOP) and payload["run"]["risk_score"] > 0
    assert created.headers["Location"] == "/api/v1/runs/run-api-1"
    run = (await client.get("/api/v1/runs/run-api-1", headers=VIEW)).json()
    assert run["action"] in {"review", "halt", "continue"} and run["evaluation"]["complete"] is True
    feed = (await client.get("/api/v1/runs/run-api-1/events", headers=VIEW)).json()
    assert len(feed) == len(LOOP)
    assert any(item["scores"].get("loop_detection", 0) > 0 for item in feed)
    alerts = (await client.get("/api/v1/runs/run-api-1/alerts", headers=VIEW)).json()
    assert alerts and alerts[0]["evidence"]["event_ids"]
    listed = (await client.get("/api/v1/runs", headers=VIEW)).json()
    assert [item["run_id"] for item in listed] == ["run-api-1"]


async def test_replayed_ingest_returns_200(memory_client):
    client, _ = memory_client
    body = ingest_body(LOOP[:2])
    first = await client.post("/api/v1/runs/run-api-2/events", json=body, headers=_headers(OP, "k-api-2"))
    second = await client.post("/api/v1/runs/run-api-2/events", json=body, headers=_headers(OP, "k-api-2"))
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["replayed"] is True


async def test_other_tenant_cannot_see_or_act_on_a_run(memory_client):
    client, _ = memory_client
    await client.post("/api/v1/runs/run-api-3/events", json=ingest_body(LOOP), headers=_headers(OP, "k-api-3"))
    assert (await client.get("/api/v1/runs/run-api-3", headers=PARTNER)).status_code == 404
    assert (await client.get("/api/v1/runs/run-api-3/events", headers=PARTNER)).status_code == 404
    assert (await client.get("/api/v1/runs", headers=PARTNER)).json() == []
    alert_id = (await client.get("/api/v1/alerts", headers=OP)).json()[0]["id"]
    assert (await client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=PARTNER)).status_code == 403


async def test_partner_operator_cannot_write_into_learning_lab(memory_client):
    client, _ = memory_client
    partner_operator = {"X-API-Key": PARTNER_OPERATOR_KEY}
    response = await client.post(
        "/api/v1/runs/run-api-4/events", json=ingest_body(LOOP), headers=_headers(partner_operator, "k-api-4")
    )
    assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_MISMATCH"


async def test_replay_fixture_endpoint_and_fixture_catalogue(memory_client):
    client, _ = memory_client
    fixtures = (await client.get("/api/v1/fixtures", headers=VIEW)).json()
    assert {item["name"] for item in fixtures} >= {"benign-support-run", "looping-refund-agent"}
    body = {"tenant_id": "learning-lab", "caller_id": "local-engineer"}
    response = await client.post(
        "/api/v1/fixtures/looping-refund-agent/replay", json=body, headers=_headers(OP, "k-fixture-1")
    )
    assert response.status_code == 201 and response.json()["run"]["action"] == "halt"
    missing = await client.post("/api/v1/fixtures/nope/replay", json=body, headers=_headers(OP, "k-fixture-2"))
    assert missing.status_code == 404


async def test_halted_run_rejects_more_events(memory_client):
    client, _ = memory_client
    fixture = {"tenant_id": "learning-lab", "caller_id": "local-engineer"}
    await client.post("/api/v1/fixtures/looping-refund-agent/replay", json=fixture, headers=_headers(OP, "k-halt"))
    replayed = (await client.get("/api/v1/runs", headers=VIEW)).json()[0]
    more = await client.post(
        f"/api/v1/runs/{replayed['run_id']}/events",
        json=ingest_body([event("after", "agent_step", 99)]),
        headers=_headers(OP, "k-after-halt"),
    )
    assert more.status_code == 409 and more.json()["error"]["code"] == "RUN_HALTED"


async def test_detectors_policy_and_taxonomy_are_public_contracts(memory_client):
    client, _ = memory_client
    detectors = (await client.get("/api/v1/detectors", headers=VIEW)).json()
    assert {item["name"] for item in detectors} == {
        "loop_detection", "tool_burst", "cost_spike", "policy_denial_streak", "injection_markers",
    }
    policy = (await client.get("/api/v1/policy", headers=VIEW)).json()
    assert policy["review_threshold"] < policy["halt_threshold"]
    taxonomy = (await client.get("/api/v1/taxonomy", headers=VIEW)).json()
    assert any(item["category"] == "unknown_remote_outcome" and item["retryable"] for item in taxonomy)


async def test_acknowledge_is_audited_and_visible_to_operators_only(memory_client):
    client, _ = memory_client
    await client.post("/api/v1/runs/run-api-5/events", json=ingest_body(LOOP), headers=_headers(OP, "k-api-5"))
    alert_id = (await client.get("/api/v1/alerts", headers=OP)).json()[0]["id"]
    ack = await client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=OP)
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged"
    operator_audit = (await client.get("/api/v1/audit", headers=OP)).json()
    assert any(item["event_type"] == "alert.acknowledged" for item in operator_audit)
    viewer_audit = (await client.get("/api/v1/audit", headers=VIEW)).json()
    assert all(item["caller_id"] == "support-viewer" for item in viewer_audit)


async def test_metrics_are_operator_only_and_queryable(memory_client):
    client, _ = memory_client
    assert (await client.get("/metrics", headers=VIEW)).status_code == 403
    await client.post("/api/v1/runs/run-api-6/events", json=ingest_body(LOOP), headers=_headers(OP, "k-api-6"))
    metrics = await client.get("/metrics", headers=OP)
    assert metrics.status_code == 200 and "p36_ingest_outcomes" in metrics.text


async def test_code_endpoint_is_allowlisted(memory_client):
    client, _ = memory_client
    assert "class LoopDetection" in (await client.get("/api/v1/code/loop_detection", headers=VIEW)).json()["source"]
    assert (await client.get("/api/v1/code/..%2Fconfig", headers=VIEW)).status_code == 404
    assert (await client.get("/api/v1/code/secrets", headers=VIEW)).status_code == 404


async def test_error_body_shape_is_stable(memory_client):
    client, _ = memory_client
    body = (await client.get("/api/v1/runs/missing", headers=VIEW)).json()
    assert set(body) == {"error", "request_id"} and body["error"]["code"] == "RUN_NOT_FOUND"


async def test_role_is_checked_before_body_validation(memory_client):
    client, _ = memory_client
    response = await client.post("/api/v1/runs/r-order/events", json={}, headers=VIEW)
    assert response.status_code == 403 and response.json()["error"]["code"] == "OPERATOR_REQUIRED"


async def test_ingest_emits_ingest_and_evaluation_spans(memory_client, span_exporter):
    client, _ = memory_client
    span_exporter.clear()
    await client.post(
        "/api/v1/runs/run-api-7/events", json=ingest_body(LOOP), headers=_headers(OP, "k-api-7")
    )
    spans = {span.name: span for span in span_exporter.get_finished_spans()}
    assert {"risk.ingest", "risk.evaluate"} <= set(spans)
    assert spans["risk.evaluate"].attributes["risk.events"] == len(LOOP)
    assert spans["risk.ingest"].attributes["risk.run_id"] == "run-api-7"
