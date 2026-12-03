"""Versioned Pydantic contracts for ingestion, runs, detectors, alerts and errors.

Data minimisation: the API accepts a SHA-256 digest and the key names of tool arguments,
never the argument values. Unknown fields are rejected, so a client cannot smuggle raw
arguments in through an extra field.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT_VERSION = "p36.v1"

EventType = Literal["llm_call", "tool_call", "tool_result", "policy_decision", "agent_step"]
Decision = Literal["allow", "deny"]
Severity = Literal["info", "low", "medium", "high", "critical"]
Action = Literal["continue", "review", "halt"]
RunStatus = Literal["monitoring", "review", "halted"]
AlertStatus = Literal["open", "acknowledged"]
Role = Literal["viewer", "operator"]

ID_PATTERN = r"^[A-Za-z0-9_.:-]{1,64}$"
TOOL_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
DIGEST_PATTERN = r"^[0-9a-f]{64}$"


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
    request_id: str


class TaxonomyEntry(BaseModel):
    category: str
    retryable: bool
    http_status: int
    meaning: str


ERROR_TAXONOMY: dict[str, tuple[bool, int, str]] = {
    "validation": (False, 422, "Request body or fields failed schema validation"),
    "authentication": (False, 401, "Missing or unknown API key"),
    "authorization": (False, 403, "Role or tenant identity does not permit this operation"),
    "not_found": (False, 404, "Run, alert or fixture is not visible in this tenant"),
    "conflict": (
        False,
        409,
        "Idempotency key reused with another payload, halted run, or duplicate event with new content",
    ),
    "payload_limit": (False, 413, "Body or run exceeds a configured size bound"),
    "dependency_timeout": (True, 503, "Store did not answer in time; safe to retry with the same Idempotency-Key"),
    "unknown_remote_outcome": (True, 504, "A write may or may not have committed; retry with the same Idempotency-Key"),
    "internal": (False, 500, "Unexpected failure; see server logs using request_id"),
}


class Principal(BaseModel):
    tenant_id: str = Field(min_length=1, max_length=80)
    caller_id: str = Field(min_length=1, max_length=80)
    role: Role


class AgentEventIn(BaseModel):
    """One event from an agent run. Arguments are represented by digest and key names only."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(pattern=ID_PATTERN, description="Client-assigned ID, unique within the run")
    type: EventType
    occurred_at: datetime
    tool: str | None = Field(default=None, pattern=TOOL_PATTERN, description="Tool name for tool events")
    args_sha256: str | None = Field(default=None, pattern=DIGEST_PATTERN, description="SHA-256 of canonical arguments")
    arg_keys: list[str] = Field(default_factory=list, max_length=20)
    decision: Decision | None = Field(default=None, description="Policy outcome for policy_decision events")
    code: str | None = Field(default=None, max_length=64)
    cost_usd: float = Field(default=0.0, ge=0, le=1000)
    tokens: int = Field(default=0, ge=0, le=10_000_000)
    latency_ms: float | None = Field(default=None, ge=0, le=3_600_000)
    content: str | None = Field(default=None, max_length=2000, description="Untrusted text returned by a tool")

    @model_validator(mode="after")
    def check_type_fields(self) -> "AgentEventIn":
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        if self.type == "tool_call" and (self.tool is None or self.args_sha256 is None):
            raise ValueError("tool_call requires tool and args_sha256")
        if self.type == "policy_decision" and self.decision is None:
            raise ValueError("policy_decision requires decision")
        return self


class StoredEvent(BaseModel):
    """An accepted event. `content` is the redacted excerpt; `scores` are per-detector event scores."""

    event_id: str
    run_id: str
    seq: int
    type: EventType
    occurred_at: datetime
    tool: str | None = None
    args_sha256: str | None = None
    arg_keys: list[str] = Field(default_factory=list)
    decision: Decision | None = None
    code: str | None = None
    cost_usd: float = 0.0
    tokens: int = 0
    latency_ms: float | None = None
    content: str | None = None
    scores: dict[str, float] = Field(default_factory=dict)
    risk: float = 0.0


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1, max_length=80, description="Must match the API key's tenant")
    caller_id: str = Field(min_length=1, max_length=80, description="Must match the API key's caller")
    agent_id: str = Field(pattern=ID_PATTERN)
    purpose: str = Field(min_length=5, max_length=200)
    correlation_id: str | None = Field(default=None, max_length=64)
    events: list[AgentEventIn] = Field(min_length=1, max_length=100)


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1, max_length=80)
    caller_id: str = Field(min_length=1, max_length=80)


class DetectorContribution(BaseModel):
    detector: str
    score: float = Field(ge=0, le=1)
    weight: float = Field(ge=0, le=1)
    contribution: float = Field(ge=0, le=1)
    findings: int = 0


class EvaluationSummary(BaseModel):
    complete: bool
    detectors_run: list[str]
    incomplete: list[str]
    elapsed_ms: float
    deadline_ms: int


class RunView(BaseModel):
    run_id: str
    tenant_id: str
    caller_id: str
    agent_id: str
    purpose: str
    correlation_id: str | None
    status: RunStatus
    risk_score: float = Field(ge=0, le=100)
    risk_level: Literal["low", "guarded", "elevated", "critical"]
    action: Action
    event_count: int
    alert_count: int
    breakdown: list[DetectorContribution]
    evaluation: EvaluationSummary
    created_at: datetime
    updated_at: datetime


class AlertView(BaseModel):
    id: str
    run_id: str
    detector: str
    severity: Severity
    score: float = Field(ge=0, le=1)
    title: str
    message: str
    evidence: dict[str, Any]
    status: AlertStatus
    created_at: datetime
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None


class IngestResult(BaseModel):
    run: RunView
    accepted: int
    duplicates: int
    new_alerts: list[AlertView]
    replayed: bool = False


class DetectorInfo(BaseModel):
    name: str
    version: str
    signal: Literal["rule", "statistical"]
    description: str
    weight: float = Field(ge=0, le=1)
    params: dict[str, float | int]


class FixtureInfo(BaseModel):
    name: str
    title: str
    description: str
    event_count: int
    expected_action: Action
    expected_detectors: list[str]


class AuditEvent(BaseModel):
    id: str
    event_type: str
    created_at: datetime
    request_id: str
    tenant_id: str
    caller_id: str
    run_id: str | None
    details: dict[str, Any]


class PolicySummary(BaseModel):
    policy_version: str
    review_threshold: float
    halt_threshold: float
    alert_min_score: float
    evaluation_deadline_ms: int
    max_events_per_run: int
    max_events_per_request: int
    max_content_chars: int
    detector_weights: dict[str, float]
