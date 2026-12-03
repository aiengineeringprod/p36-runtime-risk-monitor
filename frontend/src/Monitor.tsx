import { Play, Radio } from "lucide-react";
import { AlertCard } from "./AlertCard";
import { BreakdownBars, RiskGauge } from "./RiskGauge";
import { LiveFeed } from "./LiveFeed";
import { actionLabel, severityRank } from "./logic";
import type { AlertView, FixtureInfo, RunView, StoredEvent } from "./types";

export function MonitorPage(props: {
  fixtures: FixtureInfo[];
  runs: RunView[];
  selected: RunView | null;
  events: StoredEvent[];
  alerts: AlertView[];
  canOperate: boolean;
  busy: boolean;
  live: boolean;
  onReplay: (name: string) => void;
  onSelect: (runId: string) => void;
  onAcknowledge: (alertId: string) => void;
}) {
  const { fixtures, runs, selected, events, alerts, canOperate, busy, live } = props;
  const sortedAlerts = [...alerts].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  return (
    <section className="fade-in monitor">
      <div className="page-title">
        <div>
          <span className="eyebrow">LIVE RUN MONITOR / RISK 0-100</span>
          <h1>Run Monitor</h1>
          <p>Replay a labelled scenario or pick a run. The feed reveals events in order, the gauge shows the run's risk, and each alert shows the evidence behind it.</p>
        </div>
        <span className={`live-pill ${live ? "on" : ""}`}><Radio size={14} /> {live ? "Live" : "Paused"}</span>
      </div>
      <div className="monitor-grid">
        <aside className="card side-panel">
          <h2>Scenarios</h2>
          <p className="muted">Each replay uses the live ingest path with a unique key.</p>
          <div className="scenario-list">
            {fixtures.map((fixture) => (
              <button key={fixture.name} className="scenario" disabled={!canOperate || busy} onClick={() => props.onReplay(fixture.name)}>
                <Play size={14} /><span><strong>{fixture.title}</strong><small>expect {fixture.expected_action} · {fixture.event_count} events</small></span>
              </button>
            ))}
          </div>
          <h2>Runs</h2>
          <ul className="run-list">
            {runs.length === 0 && <li className="muted">No runs yet.</li>}
            {runs.map((run) => (
              <li key={run.run_id}>
                <button className={`run-item ${selected?.run_id === run.run_id ? "selected" : ""}`} onClick={() => props.onSelect(run.run_id)}
                  aria-pressed={selected?.run_id === run.run_id}>
                  <code>{run.run_id}</code>
                  <span className={`status status-${run.action}`}><span />{run.risk_score.toFixed(1)}</span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
        <div className="monitor-main">
          {!selected && <div className="card empty"><h2>Select or replay a run</h2><p>Nothing is selected yet.</p></div>}
          {selected && (
            <>
              <div className="card run-head">
                <div>
                  <span className="eyebrow">RUN {selected.run_id}</span>
                  <h2>{selected.purpose}</h2>
                  <p className="muted">agent {selected.agent_id} · {selected.event_count} events · {selected.alert_count} alerts · status {selected.status}</p>
                </div>
                <span className={`action-badge action-${selected.action}`}>{actionLabel(selected.action)}</span>
              </div>
              <div className="gauge-row">
                <div className="card gauge-card">
                  <h2>Risk score</h2>
                  <RiskGauge score={selected.risk_score} action={selected.action} />
                  {!selected.evaluation.complete && (
                    <p className="warning">Incomplete evaluation: {selected.evaluation.incomplete.join(", ")} did not run. Action is at least review.</p>
                  )}
                </div>
                <div className="card">
                  <h2>How the score is built</h2>
                  <BreakdownBars items={selected.breakdown} />
                </div>
              </div>
              <div className="card">
                <h2>Live feed</h2>
                <LiveFeed key={selected.run_id} events={events} live={live} />
              </div>
              <div className="card">
                <h2>Alerts and evidence</h2>
                {sortedAlerts.length === 0 && <p className="muted">No alerts. Every detector is below its alert threshold for this run.</p>}
                <div className="alert-list">
                  {sortedAlerts.map((alert) => (
                    <AlertCard key={alert.id} alert={alert} canAcknowledge={canOperate} onAcknowledge={props.onAcknowledge} />
                  ))}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

export function AlertsPage({ alerts, canOperate, onAcknowledge }: {
  alerts: AlertView[]; canOperate: boolean; onAcknowledge: (alertId: string) => void;
}) {
  const sorted = [...alerts].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
  return (
    <section className="fade-in">
      <div className="section-heading"><span className="eyebrow">TENANT ALERTS</span>
        <h1>Alerts</h1><p>Latest alerts across runs. Each one keeps the evidence that raised it. Operators acknowledge.</p></div>
      {sorted.length === 0 && <div className="card"><p className="muted">No alerts yet. Replay a scenario from the Run Monitor.</p></div>}
      <div className="alert-list">
        {sorted.map((alert) => (
          <AlertCard key={alert.id} alert={alert} canAcknowledge={canOperate} onAcknowledge={onAcknowledge} />
        ))}
      </div>
    </section>
  );
}
