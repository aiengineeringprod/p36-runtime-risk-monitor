# ADR 0003: Evaluation deadlines report incomplete results instead of silent success

**Status:** Accepted

## Context
Evaluation runs inside the request. A slow detector or a long run must not hold the request open, and a
partial result must never look like a clean one.

## Decision
The evaluator checks the clock before each detector. A detector that has not started when the deadline
has passed is listed under `evaluation.incomplete`. The action is raised to at least `review` when any
detector was skipped. The response includes `elapsed_ms` and the deadline.

## Consequences
- Unknown is treated as needing review. A reviewer sees which detectors did not run.
- Deadlines are cooperative: a single detector that runs long is not interrupted. The 1000-event cap bounds this.
- Tests exercise a zero deadline to prove the incomplete path.
