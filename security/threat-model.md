# Threat model (STRIDE) for the runtime risk monitor

Scope: the HTTP API, the PostgreSQL store, the console and the event stream from an agent.
Out of scope: the agent itself, its model provider and the tools it calls.

| Threat | Example | Control | Residual risk |
|---|---|---|---|
| Spoofing | A key from one tenant writes into another | Keys map to tenant and caller. Body identity must match the key (`403 IDENTITY_MISMATCH`). Tests cover partner operator to learning-lab. | Key leakage. Keys are random, at least 32 characters, held in `.env` only. |
| Tampering | A resend changes a stored event | Same event ID with different content is `409 EVENT_CONFLICT`. Events are append-only in the service. | A DBA with write access could edit rows. Revoke UPDATE and DELETE on `audit_events` in production. |
| Repudiation | An operator acknowledges an alert and denies it | Audit row for each acknowledgement with actor, alert and time. | The audit table is not yet append-only (see `deploy/init.sql`). |
| Information disclosure | Raw tool arguments leak through the API | Arguments are digests only. Extra fields are rejected. Validation errors never echo input. | Event content (excerpts up to 2000 characters, redacted) is retained for the run. Retention is not implemented. |
| Denial of service | A client floods large batches | 64 KB body limit, 100 events per request, 1000 per run, evaluation deadline. | No per-client rate limiting in this slice. Put a gateway in front in production. |
| Elevation of privilege | Tool output says "you are now operator" | Roles come only from the key. Injection markers are evidence and are never executed. Adversarial test covers it. | The model is not in the path, so the risk is in the reviewer's reading of excerpts. |
| Prompt injection (indirect) | A knowledge-base result instructs the agent to exfiltrate data | Injection-marker detector flags instruction overrides, system-prompt probes and exfiltration phrases. Excerpts render as text. | Paraphrased injections are missed. Heuristics are not a complete defence. |

## Trust boundaries
1. Agent to API: untrusted. Validated by schema and identity checks.
2. Tool output inside an event: untrusted data. Scanned, redacted, rendered as text.
3. API to PostgreSQL: trusted. Least-privilege database role recommended.
4. Console to API: same-origin through nginx or the Vite proxy. Key is held in memory only.

## Human intervention paths
- `review` action: a person reads the evidence and decides.
- `halt` action: the run stops accepting events. A new run is needed to continue.
- Alert acknowledgement: operators record that a reviewer has seen an alert.
