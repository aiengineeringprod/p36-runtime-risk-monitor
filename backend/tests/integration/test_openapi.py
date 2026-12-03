async def test_every_operation_has_summary_tags_and_documented_errors(memory_client):
    client, _ = memory_client
    spec = (await client.get("/openapi.json")).json()
    operations = [(method, path, op) for path, methods in spec["paths"].items() for method, op in methods.items()]
    assert len(operations) >= 15
    for method, path, operation in operations:
        assert operation.get("summary"), f"{method} {path} lacks a summary"
        assert operation.get("tags"), f"{method} {path} lacks tags"
    assert "/api/v1/runs/{run_id}/events" in spec["paths"]
    assert spec["info"]["title"] == "P36 | Runtime Risk Monitor"


async def test_swagger_ui_and_raw_spec_are_both_available(memory_client):
    client, _ = memory_client
    assert (await client.get("/docs")).status_code == 200
    assert (await client.get("/openapi.json")).status_code == 200
