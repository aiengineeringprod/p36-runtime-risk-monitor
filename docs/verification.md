# Verification

## Current fixture Compose/browser release

Run date: 2026-12-05. Namespace: `ci-p36-e34055c3bbf4`.
Source SHA-256: `c33e58ed58962d728dca558c7477c1add1b5caa0444c379ded5378d9afb3362d`.
The fingerprint matched before/after verification.

| Check | Result |
|---|---|
| Compose configuration, image builds and readiness | passed |
| Backend tests | **113 passed, zero skipped** |
| Frontend tests/build/type check | **22 passed, zero skipped** |
| Chromium browser scenarios | **4 passed, zero skipped** |
| Public readiness, OpenAPI and Swagger | passed; **17 paths** |
| Owned stack and temporary-volume cleanup | passed |

```bash
python3 .github/scripts/compose_ci.py --project-id p36 --browser
```

The browser suite uses the CI-generated process credential, never the local `.env`.
It verifies real operator replay of a halting run (risk 94.7 and detector evidence),
alerts navigation, all seven quiz answers followed by grading, and the live API
Explorer. The [working container screenshot](screenshots/container-risk-halt.png)
and [JSON/log evidence](../../../quality/ci-checks/p36-browser-release/results.json)
are retained. Earlier screenshots below remain historical native captures.

This was a fixture working-tree run, not a clean checkout or hosted Actions.
Existing databases/volumes were not changed. Live Azure, collector trace queries,
load thresholds, multi-replica behavior and independent acceptance remain unverified.
The monitor makes no model/embedding calls.

## Historical native evidence

Status date: 2026-12-03. Environment: macOS (Darwin 27.2), Python 3.14 venv, Node 26, PostgreSQL 18 (Homebrew)
on TCP 127.0.0.1:55460. The Docker engine did not respond to `docker info`, so Compose was not run.

## Commands and results

| Check | Command | Result |
|---|---|---|
| Backend unit, contract, API, adversarial and PostgreSQL tests | `TEST_DATABASE_URL=...p36_test python -m pytest -q` (from `backend/`) | **113 passed, 0 failed** |
| Backend without a database | `python -m pytest -q` | 112 passed, 1 skipped (PostgreSQL test skips without `TEST_DATABASE_URL`) |
| Backend lint | `ruff check app tests` | All checks passed |
| Frontend type check | `npm run typecheck` (tsc --noEmit) | Passed, no errors |
| Frontend unit and component tests | `vitest run` from a colon-free mirror (see below) | **22 passed, 0 failed** (3 files) |
| Frontend production build | `npm run build` | Passed (tsc and Vite) |
| Browser end-to-end | `node node_modules/@playwright/test/cli.js test` | **4 passed, 0 failed** |
| Screenshots | `node scripts/screenshots.mjs` | 11 captured, 0 console errors |
| OpenAPI export | `curl http://127.0.0.1:8236/openapi.json > api/openapi.json` | 17 paths, title "P36 \| Runtime Risk Monitor" |
| Compose config and up | `docker compose config --quiet`, `docker compose up --build -d` | **Not run.** Docker engine unresponsive (`docker info` timed out) |

**Vitest location.** The workspace path contains a colon, which breaks Vitest's jsdom suites. Vitest was run from a
copy of `frontend/` under the project scratchpad folder, with its own `npm ci`. The source of truth is the project
folder. The production build and the type check ran in the project folder and passed.

## Test inventory

- `tests/unit/test_detectors.py`: every labelled stream in `backend/fixtures/detector_streams.json`
  (positive must fire, negative must stay silent), plus boundary cases for each detector.
- `tests/unit/test_scoring.py`: severity bands, combined risk, threshold edges, deadline-zero incomplete path.
- `tests/unit/test_contracts.py`: strict schemas, digest-only arguments, timezone and bounds.
- `tests/unit/test_privacy_and_fixtures.py`: redaction, excerpt windows, scenario expectations.
- `tests/unit/test_service.py`: idempotency, dedupe, halt, retries, unknown outcome, run limit, acknowledgement.
- `tests/integration/test_api.py`: HTTP contract, roles, tenant scope, replay, halted run, metrics, spans, allowlisted source.
- `tests/integration/test_openapi.py`: every operation has a summary and tags; Swagger and raw spec are served.
- `tests/integration/test_postgres.py`: replay, idempotent replay and acknowledgement against PostgreSQL.
- `tests/adversarial/test_adversarial.py`: injected identity text, forged tenant, smuggled arguments, redaction, malformed ids, oversize bodies.
- `frontend/src/Quiz.test.tsx`, `logic.test.ts`, `Components.test.tsx`: quiz bank shape and grading, gauge and feed logic, untrusted text rendering.
- `frontend/e2e/project.spec.ts`: connect, replay, alerts shell, quiz, API Explorer.

## PRD acceptance criteria (section 12)

| Criterion | Evidence | Status |
|---|---|---|
| Setup and execution work from a clean checkout using documented commands | README run paths. Native run verified (API on 8236, console on 5236). Compose path written but not run. | **Partial.** Compose not verified. |
| API contracts and configuration are versioned | `CONTRACT_VERSION = "p36.v1"`, `GET /api/v1/policy` returns `policy_version`, `test_detectors_policy_and_taxonomy_are_public_contracts`, `api/openapi.json` | Verified |
| At least 10 positive, negative and boundary test cases | 10 labelled streams (`test_labelled_stream_matches_its_label`) plus boundary tests: `test_burst_fires_one_call_above_limit`, `test_burst_window_boundary_is_inclusive`, `test_denial_streak_is_reset_by_an_allow`, `test_cost_spike_needs_minimum_samples_before_judging`, `test_each_marker_family_is_detected`, `test_benign_text_with_similar_words_is_not_flagged`, `test_threshold_boundaries` | Verified (well above 10) |
| Authorization and tenant isolation tests pass | `test_other_tenant_cannot_see_or_act_on_a_run`, `test_partner_operator_cannot_write_into_learning_lab`, `test_viewer_cannot_ingest_replay_or_acknowledge`, `test_role_is_checked_before_body_validation`, `test_forged_tenant_in_body_is_refused`, `test_a_viewer_cannot_acknowledge_even_with_a_valid_alert_id` | Verified |
| Timeout, retry and unknown-outcome behaviour is demonstrated | `test_transient_store_timeout_before_write_is_retried`, `test_unknown_outcome_is_resolved_by_idempotency_record`, `test_exhausted_retries_report_unknown_remote_outcome`, `test_deadline_zero_marks_every_detector_incomplete_and_never_reports_clean` | Verified (in-memory store with fault injection) |
| Traces and operational metrics are queryable | `GET /metrics` (operator) returns `p36_*` counters: `test_metrics_are_operator_only_and_queryable`. Spans `risk.ingest` and `risk.evaluate`: `test_ingest_emits_ingest_and_evaluation_spans`. Jaeger in Compose (not run). | Verified natively; Jaeger not verified |
| README includes architecture, local run, test, security and troubleshooting | `README.md` sections and `docs/architecture.md` | Verified by review |
| Known limitations and deferred production controls are documented | README "Known limitations", `security/threat-model.md` residual risks, ADRs | Verified by review |

## PRD functional requirements, mapped

| FR | Where |
|---|---|
| 1. Validated request with tenant, caller, purpose, correlation | `IngestRequest`, `_check_identity` |
| 2. Versioned contracts | `contracts.py`, OpenAPI export |
| 3. Validate externally supplied proposals | Pydantic validators, `test_contracts.py` |
| 4. Deadlines, budgets, retry limits | `evaluate_run` deadline, `store_max_attempts`, body and event limits |
| 5. Persist state for idempotency, recovery and audit | `db.py` tables, `IdempotencyRow`, `AuditRow` |
| 6. Structured result with status, evidence and error codes | `IngestResult`, `AlertView.evidence`, error taxonomy |
| 7. Health, readiness and metrics | `/health/live`, `/health/ready`, `/metrics` |
| 8. Deterministic fixtures and replayable scenarios | `fixtures/`, `POST /api/v1/fixtures/{name}/replay`, `test_scenarios_produce_their_expected_action_and_detectors` |

## Not verified during the historical native run

- **Docker Compose:** `docker compose config` and `docker compose up --build -d` were not run (Docker did not respond).
  The `/health/ready` check through Compose was therefore not performed.
- **Azure:** no Azure resources, no Azure OpenAI calls, no Bicep validation. The monitor does not call a model.
- **Performance:** no p50/p95/p99 latency or throughput measurement, and no load test under a declared workload.
- **Jaeger:** spans are asserted in-process; the Jaeger UI and OTLP export were not run.
- **Concurrency under load:** the run lock is exercised by design, not by a concurrency stress test.
- **Retention and deletion:** not implemented; event content is kept for the run.
- **Audit immutability:** the revoke statement is documented, not applied.
- **Browser coverage:** Chromium only, one viewport for the e2e run; screenshots also cover 390 px.
