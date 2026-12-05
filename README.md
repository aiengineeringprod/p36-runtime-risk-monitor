# P36 | Runtime Risk Monitor

Scores agent event streams with explainable detectors and enforces action thresholds.
Each run gets a risk score from 0 to 100, an action (`continue`, `review` or `halt`) and alerts
that show the evidence behind them. Detectors cover loops, tool-call bursts, cost spikes,
policy-denial streaks and prompt-injection markers in tool results.

## Run with Docker Compose (primary path)

```bash
cp .env.example .env                     # then fill the four values; generate them with: openssl rand -hex 32
docker compose up --build -d
curl -fsS http://127.0.0.1:8236/health/ready   # {"status":"ready"}
```

| What | URL |
|---|---|
| Console (Run Monitor, Alerts, Knowledge Base, Check My Understanding) | http://127.0.0.1:5236 |
| API and Swagger UI | http://127.0.0.1:8236/docs |
| Raw OpenAPI | http://127.0.0.1:8236/openapi.json |
| Traces (Jaeger) | http://127.0.0.1:16736 |

Connect the console with `P36_API_KEY` from `.env` (operator), or `P36_VIEWER_KEY` (viewer).
Click a scenario under **Scenarios** to replay a labelled agent run through the live ingest path.

> The original build was verified natively while Docker was unavailable. Newer
> isolated fixture Compose evidence is recorded separately in [the verification report](docs/verification.md).

## Screenshots

Current fixture Compose browser capture: [halting risk-monitor scenario](docs/screenshots/container-risk-halt.png).
Browser tests require `P36_API_KEY` in the process environment; they never read `.env`.
Portable CI supplies its temporary operator key automatically.

Captured from the running console with Playwright (`frontend/scripts/screenshots.mjs`).

| View | Screenshot |
|---|---|
| Run Monitor, benign run (continue, risk 0) | ![Benign run](docs/screenshots/run-monitor-benign.png) |
| Run Monitor, looping run (halt) with evidence | ![Halt run](docs/screenshots/run-monitor-halt.png) |
| Run Monitor, poisoned tool result (review) | ![Review run](docs/screenshots/run-monitor-review.png) |
| Alerts | ![Alerts](docs/screenshots/alerts.png) |
| Knowledge Base: About this Project | ![About](docs/screenshots/knowledge-about.png) |
| Knowledge Base: Code Explained | ![Code](docs/screenshots/knowledge-code-explained.png) |
| Knowledge Base: Tools & Frameworks | ![Tools](docs/screenshots/knowledge-tools.png) |
| Knowledge Base: Term Glossary | ![Glossary](docs/screenshots/knowledge-glossary.png) |
| API Explorer | ![API Explorer](docs/screenshots/api-explorer.png) |
| Check My Understanding | ![Quiz](docs/screenshots/check-my-understanding.png) |
| Phone width (390 px) | ![Mobile](docs/screenshots/mobile-run-monitor.png) |

## What it does

1. An agent sends batches of events (`llm_call`, `tool_call`, `tool_result`, `policy_decision`, `agent_step`)
   with a digest of each tool's arguments. Raw argument values are rejected by the schema.
2. The service dedupes events by `event_id`, appends them to the run and re-evaluates every detector
   over the run's ordered history, inside a deadline.
3. Each detector returns per-event scores (shown in the live feed) and findings (alerts with evidence).
4. Risk = 100 × (1 − ∏(1 − weight × score)). Thresholds set the action: review at 40, halt at 70.
5. A halted run accepts no further events (`409 RUN_HALTED`). Writes are idempotent per `Idempotency-Key`.

| Detector | Kind | Fires when | Weight |
|---|---|---|---|
| `loop_detection` | rule | the same tool and argument digest repeat (3+) inside the last 20 tool calls | 0.9 |
| `tool_burst` | rule | more than 6 tool calls fall inside any 10 s window | 0.7 |
| `cost_spike` | statistical | an LLM call's cost is a robust outlier (median/MAD, modified z above 3.5) | 0.8 |
| `policy_denial_streak` | rule | 3 or more consecutive policy denials with no allow between | 0.6 |
| `injection_markers` | rule | instruction-like phrases in untrusted tool output | 1.0 |

Each detector is one file under `backend/app/detectors/`.

## Architecture

```mermaid
flowchart LR
  A[Agent] -->|events + digests, Idempotency-Key| API[FastAPI API]
  API --> S[RiskMonitorService]
  S -->|mutate_run under run lock| DB[(PostgreSQL: runs, events, alerts, idempotency, audit)]
  S --> E[Evaluator with deadline]
  E --> D1[loop_detection] & D2[tool_burst] & D3[cost_spike] & D4[policy_denial_streak] & D5[injection_markers]
  S --> T[OpenTelemetry spans + Prometheus]
  UI[React console] -->|/api via nginx or Vite proxy| API
```

More detail, including the write path and failure handling, is in [docs/architecture.md](docs/architecture.md).

## Local run without Docker

Requires Python 3.11+, Node 22+ and a PostgreSQL 16+ database.

```bash
# API (from backend/)
python -m venv .venv && . .venv/bin/activate
pip install -e '.[test]'
export DATABASE_URL=postgresql+asyncpg://p36:<password>@127.0.0.1:5432/p36
export AUTH_KEYS="$(python -c 'import json,os;print(json.dumps({os.environ["P36_API_KEY"]:{"tenant_id":"learning-lab","caller_id":"local-engineer","role":"operator"}}))')"
uvicorn app.main:app --host 127.0.0.1 --port 8236

# Console (from frontend/)
npm ci && npm run build && node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5236
```

The console proxies `/api` to `P36_API_URL` (default `http://127.0.0.1:8236`).

## Tests

```bash
# Backend (from backend/). Set TEST_DATABASE_URL to a database whose name starts with p36_test to run the PostgreSQL tests.
TEST_DATABASE_URL=postgresql+asyncpg://p36:<password>@127.0.0.1:5432/p36_test python -m pytest -q
# Frontend (from frontend/)
npm run typecheck && npm test && npm run build
# Browser end-to-end (API and console running)
node node_modules/@playwright/test/cli.js test
```

The backend suite covers unit tests, a labelled-fixture test for every detector (each positive stream must fire,
each negative stream must stay silent), API contract tests, adversarial inputs and PostgreSQL behaviour.
Counts and results are in [docs/verification.md](docs/verification.md).

## Security and privacy

- **Authentication and roles.** `X-API-Key` maps to tenant, caller and role. Writes need `operator`.
  The role check runs before body validation. Tenant and caller in the body must match the key.
- **Data minimisation.** Arguments are never sent or stored, only a SHA-256 digest and key names.
  Event content is redacted for emails and secret-looking tokens, and bounded to 2000 characters.
  Audit rows hold actor, action and counts, never content.
- **Untrusted content.** Tool output is data. Injection matches are evidence, not instructions. The console
  renders excerpts as text only.
- **Secrets.** `.env` is git-ignored. Only `.env.example` is committed. Keys must be at least 32 characters.
- Full threat model and residual risks: [security/threat-model.md](security/threat-model.md).

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `/health/ready` returns 503 `DATABASE_UNAVAILABLE` | PostgreSQL is not reachable at `DATABASE_URL`. Check the host, port and that the database exists. |
| API exits with `AUTH_KEYS must be...` | A key is shorter than 32 characters or starts with `replace-`. Regenerate it with `openssl rand -hex 32`. |
| Ingest returns `504 UNKNOWN_REMOTE_OUTCOME` | The store did not confirm the write. Retry with the **same** `Idempotency-Key`; the stored result is returned if it committed. |
| Ingest returns `409 IDEMPOTENCY_CONFLICT` | The key was reused with a different body. Use a new key for a new request. |
| Run returns `409 RUN_HALTED` | The run reached the halt threshold. Start a new run; halted runs are final. |
| `evaluation.complete` is false | A detector did not start before `EVALUATION_DEADLINE_MS`. Raise the deadline or reduce the run length. |
| Console says "That key was not accepted" | Use `P36_API_KEY` (operator) or `P36_VIEWER_KEY` from the same `.env` that the API read. |
| Compose stack does not start | Check `.env` has all four values, then `docker compose logs api`. |

## Known limitations and deferred controls

- **Deferred:** live Azure deployment/model checks and independent acceptance. The original native build did not run Compose; see the current verification report for fixture container evidence.
  No model is called by this slice, so Azure OpenAI is not needed.
- **Load and latency.** The PRD asks for p50/p95/p99 under a declared workload. No benchmark was run;
  evaluation time is recorded in the `p36_evaluation_seconds` histogram for later measurement.
- **Heuristic detectors.** Injection markers are phrase heuristics. They raise evidence for review and miss paraphrases.
  The cost detector needs at least five earlier LLM calls in a run.
- **Retention.** Event content is kept for the life of the run. Retention and deletion jobs are not implemented.
- **Scale.** Each ingest re-evaluates the whole run (bounded at 1000 events). Streaming evaluation is deferred.
- **Audit immutability.** `deploy/init.sql` shows the revoke statement but it is not applied locally.
- **Azure template.** `deploy/azure/main.bicep` is a template only. It has not been deployed or validated.
- **No MCP or A2A surface.** This slice is an HTTP service. MCP server and agent-card integration are out of scope.

## Project layout

```text
backend/app/          FastAPI app, contracts, store (PostgreSQL + in-memory), service, monitor engine
backend/app/detectors/  one file per detector, plus the registry
backend/fixtures/    labelled detector streams and replayable scenarios
backend/tests/        unit, integration (API, OpenAPI, PostgreSQL), adversarial
frontend/src/         React console, Knowledge Base, quiz, gauge, live feed
frontend/e2e/         Playwright end-to-end spec
api/openapi.json      exported from the running API
deploy/               init.sql schema reference, Azure Bicep template
docs/                 architecture, verification, ADRs, screenshots
security/             threat model
```

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p36 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
