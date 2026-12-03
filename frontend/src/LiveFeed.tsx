import { useEffect, useRef, useState } from "react";
import { eventHeadline, formatCost, newEventIds, revealCount, shortHash, topDetector } from "./logic";
import type { StoredEvent } from "./types";

const REVEAL_INTERVAL_MS = 320;

/**
 * Live event feed. The parent keys this component by run, so each run's rows reveal one after
 * another. Rows added by polling slide in with CSS. Event content is untrusted and is rendered
 * as text only.
 */
export function LiveFeed({ events, live }: { events: StoredEvent[]; live: boolean }) {
  const total = events.length;
  const started = useRef(Date.now());
  const [elapsed, setElapsed] = useState(0);
  const visible = revealCount(total, elapsed, REVEAL_INTERVAL_MS);

  useEffect(() => {
    if (visible >= total) return undefined;
    const timer = window.setTimeout(() => setElapsed(Date.now() - started.current), REVEAL_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [visible, total]);

  const ids = events.map((event) => event.event_id);
  const previous = useRef<string[]>([]);
  const added = newEventIds(previous.current, ids);
  useEffect(() => {
    previous.current = ids;
  });
  const fresh = new Set(added);
  const shown = events.slice(0, visible);

  return (
    <div className="feed" role="log" aria-live={live ? "polite" : "off"} aria-label="Live event feed">
      {total === 0 && <p className="muted">No events yet. Replay a scenario to start the feed.</p>}
      <ol>
        {shown.map((event) => {
          const top = topDetector(event.scores);
          return (
            <li key={event.event_id} className={`feed-row ${fresh.has(event.event_id) ? "feed-enter" : ""} ${top ? "flagged" : ""}`}>
              <span className={`feed-type type-${event.type}`}>{event.type.replace("_", " ")}</span>
              <div className="feed-body">
                <strong>{eventHeadline(event)}</strong>
                <small>
                  #{event.seq} · {event.event_id}
                  {event.args_sha256 && <> · args {shortHash(event.args_sha256)} ({event.arg_keys.join(", ") || "no keys"})</>}
                  {event.cost_usd > 0 && <> · {formatCost(event.cost_usd)}</>}
                </small>
                {event.content && <p className="feed-content">{event.content}</p>}
              </div>
              <div className="feed-scores">
                {Object.entries(event.scores).map(([name, score]) => (
                  <span key={name} className="chip" title={`${name} event score`}>{name.replace("_", " ")} {score.toFixed(2)}</span>
                ))}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
