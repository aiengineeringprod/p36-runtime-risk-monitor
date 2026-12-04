import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Activity, BookOpen, Bell, Braces, CircleHelp, Code2, Info, Layers, LogOut, ShieldCheck } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { QrCode } from "lucide-react";
import { AlertsPage, MonitorPage } from "./Monitor";
import type {
  ApiOperation, AlertView, DetectorInfo, FixtureInfo, IngestResult, PolicySummary, RunView, Session, StoredEvent, TaxonomyEntry,
} from "./types";

const knowledgePages = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const POLL_MS = 2000;

export default function App() {
  const [page, setPage] = useState("Run Monitor");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [fixtures, setFixtures] = useState<FixtureInfo[]>([]);
  const [runs, setRuns] = useState<RunView[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [events, setEvents] = useState<StoredEvent[]>([]);
  const [runAlerts, setRunAlerts] = useState<AlertView[]>([]);
  const [allAlerts, setAllAlerts] = useState<AlertView[]>([]);
  const [detectors, setDetectors] = useState<DetectorInfo[]>([]);
  const [policy, setPolicy] = useState<PolicySummary | null>(null);
  const [taxonomy, setTaxonomy] = useState<TaxonomyEntry[]>([]);
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [module, setModule] = useState("scoring");
  const [source, setSource] = useState("");

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body?.error?.message ?? `Request failed with ${response.status}`);
    return body as T;
  }, [key]);

  const canOperate = session?.role === "operator";
  const selected = runs.find((run) => run.run_id === selectedId) ?? null;

  const loadRuns = useCallback(async () => {
    const list = await api<RunView[]>("/api/v1/runs");
    setRuns(list);
    setSelectedId((current) => current || list[0]?.run_id || "");
  }, [api]);

  const loadRun = useCallback(async (runId: string) => {
    const [feed, alerts] = await Promise.all([
      api<StoredEvent[]>(`/api/v1/runs/${runId}/events`),
      api<AlertView[]>(`/api/v1/runs/${runId}/alerts`),
    ]);
    setEvents(feed);
    setRunAlerts(alerts);
  }, [api]);

  const loadAlerts = useCallback(async () => {
    setAllAlerts(await api<AlertView[]>("/api/v1/alerts"));
  }, [api]);

  useEffect(() => {
    if (!session) return;
    let disposed = false;
    Promise.all([
      api<FixtureInfo[]>("/api/v1/fixtures"), api<DetectorInfo[]>("/api/v1/detectors"),
      api<PolicySummary>("/api/v1/policy"), api<TaxonomyEntry[]>("/api/v1/taxonomy"),
    ]).then(([fixtureList, detectorList, policySummary, taxonomyList]) => {
      if (disposed) return;
      setFixtures(fixtureList); setDetectors(detectorList); setPolicy(policySummary); setTaxonomy(taxonomyList);
    }).catch((failure: Error) => { if (!disposed) setError(failure.message); });
    return () => { disposed = true; };
  }, [api, session]);

  useEffect(() => {
    if (!session) return;
    let disposed = false;
    loadRuns().catch((failure: Error) => { if (!disposed) setError(failure.message); });
    const timer = window.setInterval(() => { loadRuns().catch(() => undefined); }, POLL_MS);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [loadRuns, session]);

  useEffect(() => {
    if (!session || !selectedId) return;
    let disposed = false;
    const refresh = () => loadRun(selectedId).catch((failure: Error) => { if (!disposed) setError(failure.message); });
    refresh();
    const timer = window.setInterval(refresh, POLL_MS);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [loadRun, selectedId, session]);

  useEffect(() => {
    if (!session || page !== "Alerts") return;
    loadAlerts().catch((failure: Error) => setError(failure.message));
  }, [loadAlerts, page, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => { if (!disposed) setSource(result.source); })
      .catch((failure: Error) => { if (!disposed) setSource(failure.message); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    fetch("/openapi.json").then((response) => response.json()).then((schema: {
      paths: Record<string, Record<string, { summary?: string }>>;
    }) => {
      if (disposed) return;
      setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).map(([method, operation]) => ({ path, method: method.toUpperCase(), summary: operation.summary ?? "" }))));
    }).catch(() => { if (!disposed) setOperations([]); });
    return () => { disposed = true; };
  }, [page]);

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      if (!response.ok) throw new Error("That key was not accepted.");
      const result = (await response.json()) as Session;
      setKey(keyDraft);
      setKeyDraft("");
      setSession(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not connect");
    }
  }

  function disconnect() {
    setKey(""); setSession(null); setRuns([]); setSelectedId(""); setEvents([]); setRunAlerts([]); setAllAlerts([]);
  }

  async function replay(name: string) {
    setBusy(true);
    setError("");
    try {
      const result = await api<IngestResult>(`/api/v1/fixtures/${name}/replay`, {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ tenant_id: session?.tenant_id, caller_id: session?.caller_id }),
      });
      setSelectedId(result.run.run_id);
      await loadRuns();
      await loadRun(result.run.run_id);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Replay failed");
    } finally {
      setBusy(false);
    }
  }

  async function acknowledge(alertId: string) {
    setError("");
    try {
      await api<AlertView>(`/api/v1/alerts/${alertId}/acknowledge`, { method: "POST" });
      await loadRun(selectedId);
      if (page === "Alerts") await loadAlerts();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Acknowledge failed");
    }
  }

  const nav = (label: string, Icon: LucideIcon, sub = false) => (
    <button key={label} className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
      onClick={() => setPage(label)} aria-current={page === label ? "page" : undefined}>
      <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}
    </button>
  );

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><ShieldCheck size={26} /><div><strong>P36 Risk Monitor</strong><small>Runtime trust</small></div></div>
        <nav aria-label="Main navigation">
          <span className="nav-label">WORKSPACE</span>
          {nav("Run Monitor", Activity)}
          {nav("Alerts", Bell)}
          <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
          {knowledgePages.map((label, index) => nav(label, [Info, QrCode, Code2, Layers, BookOpen, Braces][index], true))}
        </nav>
        <div className="sidebar-bottom">
          {nav("Check My Understanding", CircleHelp)}
          <div className="session-card">
            <div>{session ? `Connected as ${session.role}` : "Workspace disconnected"}<small>{session ? session.tenant_id : "Connect with your API key"}</small></div>
            {session && <button className="icon-button" onClick={disconnect} aria-label="Disconnect"><LogOut size={16} /></button>}
          </div>
        </div>
      </aside>
      <main>
        {!session && (
          <form className="connect card" onSubmit={connect}>
            <div><strong>Connect to the risk monitor</strong><p>Use P36_API_KEY from your local .env (operator), or P36_VIEWER_KEY (viewer). The key stays in memory and is cleared on refresh.</p></div>
            <label className="sr-only" htmlFor="api-key">API key</label>
            <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
            <button className="primary" type="submit">Connect</button>
          </form>
        )}
        {error && <div className="error" role="alert">{error}</div>}
        {session && page === "Run Monitor" && (
          <MonitorPage
            fixtures={fixtures} runs={runs} selected={selected} events={events} alerts={runAlerts}
            canOperate={canOperate} busy={busy} live={Boolean(selected)}
            onReplay={replay} onSelect={setSelectedId} onAcknowledge={acknowledge}
          />
        )}
        {session && page === "Alerts" && <AlertsPage alerts={allAlerts} canOperate={canOperate} onAcknowledge={acknowledge} />}
        {knowledgePages.filter((label) => label !== "API Explorer" && label !== "From the Book").includes(page) &&
          <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        {page === "API Explorer" && (
          <section className="fade-in">
            <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every operation below is loaded from the running backend's OpenAPI schema. Swagger is embedded underneath.</p></div></div>
            <div className="notice">Send X-API-Key on protected routes. Writes need the operator role and an Idempotency-Key. Tenant and caller must match the credential.</div>
            <div className="api-list">{operations.map((operation) => (
              <article className="card api-row" key={`${operation.method}${operation.path}`}>
                <span className={`method method-${operation.method.toLowerCase()}`}>{operation.method}</span>
                <code>{operation.path}</code><span>{operation.summary}</span>
              </article>
            ))}</div>
            <div className="knowledge-grid api-examples">
              <article className="card"><h2>Error taxonomy</h2>
                <table><thead><tr><th>Category</th><th>Retryable</th><th>Meaning</th></tr></thead>
                  <tbody>{taxonomy.map((entry) => <tr key={entry.category}><td><code>{entry.category}</code></td><td>{entry.retryable ? "yes" : "no"}</td><td>{entry.meaning}</td></tr>)}</tbody></table>
              </article>
              <article className="card"><h2>Active policy</h2>
                {policy && <ul className="policy-list">
                  <li>Review at {policy.review_threshold}, halt at {policy.halt_threshold}</li>
                  <li>Evaluation deadline {policy.evaluation_deadline_ms} ms</li>
                  <li>Up to {policy.max_events_per_run} events per run, {policy.max_events_per_request} per request</li>
                  <li>Content bound {policy.max_content_chars} characters, redacted before storage</li>
                </ul>}
                <h2>Detector weights</h2>
                <ul className="policy-list">{detectors.map((item) => <li key={item.name}><code>{item.name}</code> weight {item.weight.toFixed(2)} · {item.signal}</li>)}</ul>
              </article>
            </div>
            <iframe className="swagger-frame" title="Swagger UI" src="/docs" />
          </section>
        )}
      </main>
    </div>
  );
}
