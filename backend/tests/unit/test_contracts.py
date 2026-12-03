import pytest
from pydantic import ValidationError

from app.contracts import AgentEventIn, IngestRequest
from tests.helpers import event, ingest_body

DIGEST = "a" * 64


def test_valid_tool_call_is_accepted():
    payload = event("e1", "tool_call", tool="lookup_order", args_sha256=DIGEST, arg_keys=["order_id"])
    model = AgentEventIn.model_validate(payload)
    assert model.tool == "lookup_order"


@pytest.mark.parametrize(
    "payload",
    [
        event("e2", "tool_call", tool="lookup_order"),  # digest missing
        event("e3", "tool_call", args_sha256=DIGEST),  # tool missing
        event("e4", "policy_decision"),  # decision missing
        event("e5", "agent_step", tool="Bad Tool!"),  # tool pattern
        event("e6", "agent_step", args_sha256="XYZ"),  # not a 64-hex digest
        event("e7", "agent_step", cost_usd=-1),  # negative cost
        event("e8", "agent_step", content="x" * 2001),  # over the content bound
        event("e9 with space", "agent_step"),  # event_id pattern
        event("e10", "unknown_type"),  # unknown event type
    ],
)
def test_invalid_events_are_rejected(payload):
    with pytest.raises(ValidationError):
        AgentEventIn.model_validate(payload)


def test_raw_arguments_are_rejected_by_design():
    with pytest.raises(ValidationError):
        payload = event("e11", "tool_call", tool="lookup_order", args_sha256=DIGEST, args={"order_id": "x"})
        AgentEventIn.model_validate(payload)


def test_naive_timestamps_are_rejected():
    payload = event("e12", "agent_step")
    payload["occurred_at"] = "2026-12-03T10:00:00"
    with pytest.raises(ValidationError):
        AgentEventIn.model_validate(payload)


def test_ingest_request_rejects_extra_fields_and_empty_batches():
    body = ingest_body([event("e13", "agent_step")])
    body["tenant"] = "other"
    with pytest.raises(ValidationError):
        IngestRequest.model_validate(body)
    with pytest.raises(ValidationError):
        IngestRequest.model_validate(ingest_body([]))
