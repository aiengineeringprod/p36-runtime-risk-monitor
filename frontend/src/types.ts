export type Role = "viewer" | "operator";
export type Session = { tenant_id: string; caller_id: string; role: Role };
export type EventType = "llm_call" | "tool_call" | "tool_result" | "policy_decision" | "agent_step";
export type Action = "continue" | "review" | "halt";
export type RunStatus = "monitoring" | "review" | "halted";
export type Severity = "info" | "low" | "medium" | "high" | "critical";
export type RiskLevel = "low" | "guarded" | "elevated" | "critical";

export type DetectorContribution = { detector: string; score: number; weight: number; contribution: number; findings: number };
export type EvaluationSummary = { complete: boolean; detectors_run: string[]; incomplete: string[]; elapsed_ms: number; deadline_ms: number };

export type RunView = {
  run_id: string; tenant_id: string; caller_id: string; agent_id: string; purpose: string;
  correlation_id: string | null; status: RunStatus; risk_score: number; risk_level: RiskLevel; action: Action;
  event_count: number; alert_count: number; breakdown: DetectorContribution[]; evaluation: EvaluationSummary;
  created_at: string; updated_at: string;
};

export type StoredEvent = {
  event_id: string; run_id: string; seq: number; type: EventType; occurred_at: string;
  tool: string | null; args_sha256: string | null; arg_keys: string[]; decision: "allow" | "deny" | null;
  code: string | null; cost_usd: number; tokens: number; latency_ms: number | null; content: string | null;
  scores: Record<string, number>; risk: number;
};

export type AlertView = {
  id: string; run_id: string; detector: string; severity: Severity; score: number; title: string; message: string;
  evidence: { event_ids: string[]; metrics: Record<string, unknown>; excerpts: string[]; dedupe_key?: string };
  status: "open" | "acknowledged"; created_at: string; acknowledged_by: string | null; acknowledged_at: string | null;
};

export type IngestResult = { run: RunView; accepted: number; duplicates: number; new_alerts: AlertView[]; replayed: boolean };
export type FixtureInfo = {
  name: string; title: string; description: string; event_count: number; expected_action: Action; expected_detectors: string[];
};
export type DetectorInfo = { name: string; version: string; signal: string; description: string; weight: number; params: Record<string, number> };
export type PolicySummary = {
  policy_version: string; review_threshold: number; halt_threshold: number; alert_min_score: number;
  evaluation_deadline_ms: number; max_events_per_run: number; max_events_per_request: number; max_content_chars: number;
  detector_weights: Record<string, number>;
};
export type ApiOperation = { path: string; method: string; summary: string };
export type TaxonomyEntry = { category: string; retryable: boolean; http_status: number; meaning: string };
