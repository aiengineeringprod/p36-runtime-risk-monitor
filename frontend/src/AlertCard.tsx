import { CheckCircle2 } from "lucide-react";
import type { AlertView } from "./types";

/** An alert with the evidence that triggered it. Excerpts are untrusted text and render as text only. */
export function AlertCard({ alert, canAcknowledge, onAcknowledge }: {
  alert: AlertView; canAcknowledge: boolean; onAcknowledge?: (id: string) => void;
}) {
  return (
    <article className={`alert alert-${alert.severity}`} aria-label={`${alert.severity} alert: ${alert.title}`}>
      <header>
        <span className={`severity severity-${alert.severity}`}>{alert.severity}</span>
        <strong>{alert.title}</strong>
        <code>{alert.detector}</code>
        <span className="alert-score">score {alert.score.toFixed(2)}</span>
      </header>
      <p>{alert.message}</p>
      <details open>
        <summary>Evidence</summary>
        <dl>
          <dt>Events</dt>
          <dd>{alert.evidence.event_ids.length === 0 ? "run-level" : alert.evidence.event_ids.map((id) => <code key={id} className="chip">{id}</code>)}</dd>
          <dt>Metrics</dt>
          <dd><pre>{JSON.stringify(alert.evidence.metrics, null, 2)}</pre></dd>
          {alert.evidence.excerpts.length > 0 && <>
            <dt>Untrusted excerpt</dt>
            <dd>{alert.evidence.excerpts.map((text, index) => <blockquote key={index}>{text}</blockquote>)}</dd>
          </>}
        </dl>
      </details>
      <footer>
        {alert.status === "acknowledged"
          ? <span className="ack"><CheckCircle2 size={15} /> Acknowledged by {alert.acknowledged_by}</span>
          : canAcknowledge && onAcknowledge && <button className="secondary" onClick={() => onAcknowledge(alert.id)}>Acknowledge</button>}
      </footer>
    </article>
  );
}
