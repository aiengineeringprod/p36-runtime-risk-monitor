-- Schema reference for P36. The application also creates these tables with SQLAlchemy create_all,
-- so this file is idempotent (IF NOT EXISTS) and documents the shape for reviewers and DBAs.
CREATE TABLE IF NOT EXISTS runs (
  tenant_id VARCHAR(80) NOT NULL,
  run_id VARCHAR(64) NOT NULL,
  caller_id VARCHAR(80) NOT NULL,
  agent_id VARCHAR(64) NOT NULL,
  purpose VARCHAR(200) NOT NULL,
  correlation_id VARCHAR(64),
  status VARCHAR(16) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ DEFAULT now(),
  summary JSONB,
  PRIMARY KEY (tenant_id, run_id)
);

CREATE TABLE IF NOT EXISTS events (
  pk SERIAL PRIMARY KEY,
  tenant_id VARCHAR(80) NOT NULL,
  run_id VARCHAR(64) NOT NULL,
  event_id VARCHAR(64) NOT NULL,
  seq INTEGER NOT NULL,
  record JSONB NOT NULL,
  CONSTRAINT uq_event_per_run UNIQUE (tenant_id, run_id, event_id)
);
CREATE INDEX IF NOT EXISTS ix_events_tenant ON events (tenant_id);

CREATE TABLE IF NOT EXISTS alerts (
  id VARCHAR(36) PRIMARY KEY,
  tenant_id VARCHAR(80) NOT NULL,
  run_id VARCHAR(64) NOT NULL,
  detector VARCHAR(64) NOT NULL,
  dedupe_key VARCHAR(200) NOT NULL,
  status VARCHAR(16) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  record JSONB NOT NULL,
  CONSTRAINT uq_alert_per_run UNIQUE (tenant_id, run_id, detector, dedupe_key)
);
CREATE INDEX IF NOT EXISTS ix_alerts_tenant ON alerts (tenant_id);

CREATE TABLE IF NOT EXISTS idempotency (
  tenant_id VARCHAR(80) NOT NULL,
  idempotency_key VARCHAR(128) NOT NULL,
  fingerprint VARCHAR(64) NOT NULL,
  result JSONB NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (tenant_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS audit_events (
  id VARCHAR(36) PRIMARY KEY,
  tenant_id VARCHAR(80) NOT NULL,
  caller_id VARCHAR(80) NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now(),
  event JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_audit_tenant ON audit_events (tenant_id);
CREATE INDEX IF NOT EXISTS ix_audit_caller ON audit_events (caller_id);

-- Production hardening (not applied to the local stack): append-only audit.
-- REVOKE UPDATE, DELETE ON audit_events FROM p36_app;
