# ADR 0001: A single locked write path per run

**Status:** Accepted

## Context
An ingest must dedupe events, evaluate the whole run, raise alerts once and record an idempotency
result. Two concurrent batches for the same run could otherwise both evaluate against stale history
and both append alerts.

## Decision
Every run write goes through `Store.mutate_run`. The PostgreSQL store takes `SELECT ... FOR UPDATE`
on the run row, passes the current state to a pure planner, and writes the plan in the same
transaction. The in-memory store uses one asyncio lock per run.

## Consequences
- Events, alerts, summary, idempotency record and audit row commit together or not at all.
- Concurrent batches for one run serialise. This bounds throughput per run, which is acceptable for run-scoped streams.
- The planner is pure, so the rules are unit-testable without a database.
