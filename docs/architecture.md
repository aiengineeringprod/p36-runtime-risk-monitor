# Architecture

## Components

| Component | Responsibility | Code |
|---|---|---|
| API (FastAPI) | Authentication, roles, body limits, validation, routes, OpenAPI | `backend/app/main.py` |
| Contracts (Pydantic v2) | Versioned request, event, run, alert and error shapes | `backend/app/contracts.py` |
| Service | Ingest planner, idempotency, unknown-outcome resolution, replay, reads | `backend/app/service.py` |
| Store contract | One write path, `mutate_run`, under a per-run lock | `backend/app/store.py` |
| PostgreSQL store | Row lock with `SELECT ... FOR UPDATE`, one transaction per write | `backend/app/db.py` |
| In-memory store | Same contract for tests, with fault injection | `backend/app/memory_store.py` |
| Evaluator | Runs all detectors in order inside a deadline; builds the breakdown | `backend/app/monitor/evaluator.py` |
| Scoring | Severity bands, combined risk, action thresholds | `backend/app/monitor/scoring.py` |
| Detectors | Five pure detectors, one file each | `backend/app/detectors/` |
| Privacy | Redaction before storage and excerpt windows for evidence | `backend/app/privacy.py` |
| Telemetry | OpenTelemetry spans and Prometheus metrics | `backend/app/telemetry.py` |
| Console | Run Monitor, Alerts, Knowledge Base, quiz, API Explorer | `frontend/src/` |

## Event lifecycle

1. **Authenticate.** `X-API-Key` maps to a principal. Unknown keys get `401`.
2. **Authorise.** Writes need `operator`. The check is a dependency, so it runs before body validation.
3. **Validate.** Pydantic rejects extra fields, raw arguments, naive timestamps, bad digests and oversize content.
4. **Plan under lock.** The store locks the run row and passes the current state to the planner.
   - A halted run is refused (`409 RUN_HALTED`).
   - Events are deduplicated by `event_id`. Same content is a duplicate; different content is `409 EVENT_CONFLICT`.
   - The whole history is evaluated inside the deadline.
   - New findings above `alert_min_score` raise alerts, once per dedupe key.
   - At the halt threshold the run is halted and one `risk_threshold` alert is raised.
5. **Commit.** Run summary, events, alerts, idempotency record and audit row commit in one transaction.
6. **Respond.** `201` with the run view, or `200` with `replayed: true` for a stored result.

## Write path and failure handling

```mermaid
sequenceDiagram
  participant Agent
  participant API
  participant Store
  Agent->>API: POST events (Idempotency-Key)
  API->>Store: mutate_run(run lock)
  Store-->>API: planner result (writes or replay)
  alt commit acknowledged
    API-->>Agent: 201 or 200 replayed
  else timeout (outcome unknown)
    API->>Store: find_idempotent(key)
    alt fingerprint matches
      API-->>Agent: stored result, replayed true
    else no record and attempts left
      API->>Store: retry after backoff
    else attempts exhausted
      API-->>Agent: 504 UNKNOWN_REMOTE_OUTCOME (retry with same key)
    end
  end
```

## Detection model

- **Per-event scores** feed the live feed. The highest score per event is shown as a chip.
- **Findings** become alerts when their score is at least `alert_min_score` (0.4).
- **Breakdown.** Each detector contributes `weight × best finding score`.
- **Risk.** `100 × (1 − ∏(1 − contribution))`. Independent evidence strengthens the score; the result stays within 0 to 100.
- **Actions.** `continue` below 40, `review` from 40, `halt` from 70. Thresholds come from configuration.
- **Incomplete evaluation.** If the deadline passes before a detector starts, the response lists it under
  `evaluation.incomplete` and the action is at least `review`.

## Data

| Table | Holds | Notes |
|---|---|---|
| `runs` | Summary JSON, status, caller, agent, purpose | Composite key `(tenant_id, run_id)` |
| `events` | Redacted event records in order | Unique per `(tenant_id, run_id, event_id)` |
| `alerts` | Alert records and status | Unique per dedupe key within a run |
| `idempotency` | Fingerprint and stored result per tenant key | Source of truth for replay and unknown-outcome resolution |
| `audit_events` | Actor, action, counts and ids | No content |

## Deployment shape

- **Compose:** PostgreSQL 16, API (port 8236 on loopback), nginx console (5236), Jaeger (16736). Test profile runs the backend and frontend suites.
- **Azure (template only):** `deploy/azure/main.bicep` sketches Container Apps, PostgreSQL Flexible Server and managed identity. It is not deployed.
