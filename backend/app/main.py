import hmac
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    ERROR_TAXONOMY,
    ID_PATTERN,
    AlertView,
    AuditEvent,
    DetectorInfo,
    DomainError,
    ErrorResponse,
    FixtureInfo,
    IngestRequest,
    IngestResult,
    PolicySummary,
    Principal,
    ReplayRequest,
    RunView,
    StoredEvent,
    TaxonomyEntry,
)
from .db import Store
from .detectors import default_detectors
from .fixtures_loader import scenario_info
from .service import RiskMonitorService
from .telemetry import configure_tracing

logger = logging.getLogger("p36")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)

SOURCE_MODULES = {
    "config": "config.py",
    "contracts": "contracts.py",
    "store": "store.py",
    "db": "db.py",
    "memory_store": "memory_store.py",
    "service": "service.py",
    "privacy": "privacy.py",
    "fixtures_loader": "fixtures_loader.py",
    "monitor_base": "monitor/base.py",
    "scoring": "monitor/scoring.py",
    "evaluator": "monitor/evaluator.py",
    "registry": "detectors/__init__.py",
    "loop_detection": "detectors/loop_detection.py",
    "tool_burst": "detectors/tool_burst.py",
    "cost_spike": "detectors/cost_spike.py",
    "policy_denial_streak": "detectors/policy_denial_streak.py",
    "injection_markers": "detectors/injection_markers.py",
    "main": "main.py",
}

RunId = Annotated[str, PathParam(pattern=ID_PATTERN, description="Run identifier, unique per tenant")]
AlertId = Annotated[str, PathParam(pattern=ID_PATTERN, description="Alert identifier")]
FixtureName = Annotated[str, PathParam(pattern=r"^[a-z0-9-]{1,64}$", description="Scenario name")]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")]


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]


def require_operator(principal: Principal) -> Principal:
    if principal.role != "operator":
        raise DomainError(403, "OPERATOR_REQUIRED", "This operation requires the operator role")
    return principal


async def authorize_operator(principal: Identity) -> Principal:
    # A dependency, so the role is checked before FastAPI validates the request body.
    return require_operator(principal)


Operator = Annotated[Principal, Depends(authorize_operator)]


def create_app(settings: Settings | None = None, store: Any | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        app.state.settings = configured
        app.state.store = store or Store(configured.database_url)
        app.state.service = RiskMonitorService(configured, app.state.store, default_detectors())
        tracing = configure_tracing()
        try:
            await app.state.store.initialize()
            yield
        finally:
            await app.state.store.close()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P36 | Runtime Risk Monitor",
        version="1.0.0",
        description=(
            "Scores agent event streams with explainable detectors: loop detection, tool-call bursts, "
            "cost spikes, policy-denial streaks and prompt-injection markers in tool results. Each run has a "
            "risk score (0 to 100), an action (continue, review or halt) and alerts with the evidence that "
            "triggered them. Agents send events with argument digests only. Writes require X-API-Key with the "
            "operator role and an Idempotency-Key. A halted run accepts no further events. Errors use "
            "{error: {code, message}, request_id}."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 413, 422, 503, 504)},
        swagger_ui_parameters={"persistAuthorization": False},
        openapi_tags=[
            {"name": "Runs", "description": "Ingest agent events and read run risk, breakdown and event feed."},
            {"name": "Alerts", "description": "Alerts raised by detectors, with evidence. Operators acknowledge."},
            {"name": "Detectors", "description": "Detector catalogue, weights and parameters."},
            {"name": "Fixtures", "description": "Replayable labelled scenarios for demonstrations and tests."},
            {"name": "Policy", "description": "Active thresholds, limits and detector weights. No secrets."},
            {"name": "Audit", "description": "Structured audit events. Viewers see their own caller ID only."},
            {"name": "Contracts", "description": "Error taxonomy and contract version."},
            {"name": "Operations", "description": "Health, readiness and metrics."},
            {"name": "Knowledge", "description": "Allowlisted learning source."},
            {"name": "Session", "description": "Authenticated identity."},
        ],
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        length = request.headers.get("content-length")
        limit = request.app.state.settings.max_body_bytes if hasattr(request.app.state, "settings") else 65536
        if length and length.isdigit() and int(length) > limit:
            response = error_response(request, 413, "PAYLOAD_TOO_LARGE", f"Request body exceeds {limit} bytes")
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request input: event content and purposes are untrusted.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())[:300]
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(RecursionError)
    async def too_deep(request: Request, exc: RecursionError):
        logger.warning("payload_too_deep request_id=%s", request.state.request_id)
        return error_response(request, 422, "PAYLOAD_TOO_DEEP", "Request JSON nests too deeply")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "contract": CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            await request.app.state.store.ready()
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity")
    async def session(principal: Identity) -> Principal:
        return principal

    @app.get(
        "/api/v1/detectors",
        response_model=list[DetectorInfo],
        tags=["Detectors"],
        summary="Detector catalogue with weights and parameters",
        description="Each detector scores events and raises findings. Weights combine into the run risk score.",
    )
    async def detectors(request: Request, principal: Identity) -> list[DetectorInfo]:
        return request.app.state.service.detector_infos()

    @app.get(
        "/api/v1/policy",
        response_model=PolicySummary,
        tags=["Policy"],
        summary="Active thresholds, limits and detector weights",
    )
    async def policy(request: Request, principal: Identity) -> PolicySummary:
        return request.app.state.service.policy_summary()

    @app.get(
        "/api/v1/taxonomy",
        response_model=list[TaxonomyEntry],
        tags=["Contracts"],
        summary="Normalised error taxonomy",
    )
    async def taxonomy(principal: Identity) -> list[TaxonomyEntry]:
        return [
            TaxonomyEntry(category=category, retryable=retryable, http_status=status, meaning=meaning)
            for category, (retryable, status, meaning) in ERROR_TAXONOMY.items()
        ]

    @app.get(
        "/api/v1/fixtures",
        response_model=list[FixtureInfo],
        tags=["Fixtures"],
        summary="Replayable scenarios with their expected outcome",
    )
    async def fixtures(request: Request, principal: Identity) -> list[FixtureInfo]:
        return scenario_info(list(request.app.state.service.scenarios.values()))

    @app.post(
        "/api/v1/fixtures/{name}/replay",
        response_model=IngestResult,
        status_code=201,
        tags=["Fixtures"],
        summary="Replay a labelled scenario through the ingest pipeline (operator)",
        description="Creates a run from a fixture using the same path as a live agent. Requires Idempotency-Key.",
        responses={200: {"description": "Replay of a stored result"}},
    )
    async def replay(
        name: FixtureName,
        body: ReplayRequest,
        request: Request,
        response: Response,
        principal: Operator,
        idempotency_key: IdempotencyKey,
    ) -> IngestResult:
        result = await request.app.state.service.replay(
            principal, name, body, idempotency_key, request.state.request_id
        )
        if result.replayed:
            response.status_code = 200
        return result

    @app.post(
        "/api/v1/runs/{run_id}/events",
        response_model=IngestResult,
        status_code=201,
        tags=["Runs"],
        summary="Ingest a batch of agent events (operator)",
        description=(
            "Appends up to 100 events, deduplicated by event_id, evaluates every detector inside the deadline, "
            "raises alerts and returns the run with its risk score and action. Requires Idempotency-Key. "
            "Replaying the same key and body returns 200 with replayed=true. Reusing the key with another body "
            "returns 409. A halted run returns 409 RUN_HALTED."
        ),
        responses={200: {"description": "Replay of a stored result"}},
    )
    async def ingest_events(
        run_id: RunId,
        body: IngestRequest,
        request: Request,
        response: Response,
        principal: Operator,
        idempotency_key: IdempotencyKey,
    ) -> IngestResult:
        result = await request.app.state.service.ingest(
            principal, run_id, body, idempotency_key, request.state.request_id
        )
        if result.replayed:
            response.status_code = 200
        response.headers["Location"] = f"/api/v1/runs/{run_id}"
        return result

    @app.get(
        "/api/v1/runs",
        response_model=list[RunView],
        tags=["Runs"],
        summary="Latest 50 runs in the authenticated tenant",
    )
    async def list_runs(request: Request, principal: Identity) -> list[RunView]:
        return await request.app.state.service.list_runs(principal)

    @app.get(
        "/api/v1/runs/{run_id}",
        response_model=RunView,
        tags=["Runs"],
        summary="One run: risk score, action, breakdown and evaluation status",
    )
    async def get_run(run_id: RunId, request: Request, principal: Identity) -> RunView:
        return await request.app.state.service.get_run(principal, run_id)

    @app.get(
        "/api/v1/runs/{run_id}/events",
        response_model=list[StoredEvent],
        tags=["Runs"],
        summary="Event feed for a run with per-detector event scores",
    )
    async def run_events(run_id: RunId, request: Request, principal: Identity) -> list[StoredEvent]:
        return await request.app.state.service.get_events(principal, run_id)

    @app.get(
        "/api/v1/runs/{run_id}/alerts",
        response_model=list[AlertView],
        tags=["Alerts"],
        summary="Alerts for one run, newest first",
    )
    async def run_alerts(run_id: RunId, request: Request, principal: Identity) -> list[AlertView]:
        return await request.app.state.service.list_alerts(principal, run_id)

    @app.get(
        "/api/v1/alerts",
        response_model=list[AlertView],
        tags=["Alerts"],
        summary="Latest 100 alerts in the authenticated tenant",
    )
    async def alerts(request: Request, principal: Identity) -> list[AlertView]:
        return await request.app.state.service.list_alerts(principal)

    @app.post(
        "/api/v1/alerts/{alert_id}/acknowledge",
        response_model=AlertView,
        tags=["Alerts"],
        summary="Acknowledge an alert (operator); acknowledging twice is safe",
    )
    async def acknowledge(alert_id: AlertId, request: Request, principal: Operator) -> AlertView:
        return await request.app.state.service.acknowledge(principal, alert_id)

    @app.get(
        "/api/v1/audit",
        response_model=list[AuditEvent],
        tags=["Audit"],
        summary="Latest 100 audit events visible to the caller",
        description="Operators see every event in their tenant. Viewers see events for their own caller ID only.",
    )
    async def audit(request: Request, principal: Identity) -> list[dict]:
        return await request.app.state.service.audit(principal)

    @app.get("/api/v1/code/{module}", tags=["Knowledge"], summary="Allowlisted learning source")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        if module not in SOURCE_MODULES:
            raise DomainError(404, "MODULE_NOT_FOUND", f"Choose one of: {', '.join(SOURCE_MODULES)}")
        path = Path(__file__).parent / SOURCE_MODULES[module]
        return {"module": f"app/{SOURCE_MODULES[module]}", "source": path.read_text(encoding="utf-8")}

    @app.get("/metrics", tags=["Operations"], summary="Operator-only Prometheus metrics")
    async def metrics(principal: Operator) -> Response:
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    return app


app = create_app()
