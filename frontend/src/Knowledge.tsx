import { BookOpen, Code2, Gauge, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "config", "contracts", "store", "db", "memory_store", "service", "privacy", "fixtures_loader",
  "monitor_base", "scoring", "evaluator", "registry", "loop_detection", "tool_burst", "cost_spike",
  "policy_denial_streak", "injection_markers", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  config: "Settings from the environment: thresholds, deadline, limits and the allowlisted API keys.",
  contracts: "Versioned Pydantic contracts. Extra fields are rejected and arguments exist only as digests.",
  store: "The store contract. Every run write goes through one locked mutate_run call.",
  db: "PostgreSQL implementation: SELECT FOR UPDATE on the run, then one transaction for all writes.",
  memory_store: "Test store with fault injection for lost acknowledgements and timeouts.",
  service: "Ingest planner: halts, dedupe, evaluation, alerts, idempotency and unknown-outcome resolution.",
  privacy: "Redaction before storage: emails and secret-looking tokens are removed from content.",
  fixtures_loader: "Turns labelled fixture streams into agent-shaped payloads with argument digests.",
  monitor_base: "The detector contract: pure functions returning event scores and findings.",
  scoring: "Severity bands, the independent-evidence risk formula and the action thresholds.",
  evaluator: "Runs every detector inside a deadline and reports incomplete evaluations honestly.",
  registry: "The one list of detectors, in evaluation order.",
  loop_detection: "Rule: the same tool with the same argument digest repeated inside a window.",
  tool_burst: "Rule: more tool calls than the limit inside a sliding time window.",
  cost_spike: "Statistical: a robust outlier test (median and MAD) over an LLM run's cost history.",
  policy_denial_streak: "Rule: consecutive policy denials with no allow between them.",
  injection_markers: "Rule: instruction-like phrases inside untrusted tool results, with redacted excerpts.",
  main: "FastAPI routes, authentication, role checks, body limits and the allowlisted source endpoint.",
};

export function DetectionFlow() {
  const stages = [
    ["01", "Events", "Digests only"],
    ["02", "Detectors", "Five pure scorers"],
    ["03", "Combine", "Product of factors"],
    ["04", "Thresholds", "Continue, review, halt"],
    ["05", "Evidence", "IDs and metrics"],
  ];
  return (
    <svg className="flow-svg" viewBox="0 0 900 170" role="img" aria-label="Events flow through detectors, scoring, thresholds and evidence">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" className="arrow-head" />
        </marker>
      </defs>
      {stages.map(([number, title, caption], index) => {
        const x = 10 + index * 178;
        return (
          <g key={number} className={`flow-node node-${index}`} style={{ animationDelay: `${index * 0.35}s` }}>
            <rect x={x} y="30" width="150" height="104" rx="14" />
            <text x={x + 14} y="56" className="flow-number">{number}</text>
            <text x={x + 14} y="82" className="flow-title">{title}</text>
            <text x={x + 14} y="110" className="flow-caption">{caption}</text>
            {index < stages.length - 1 && (
              <line x1={x + 152} y1="82" x2={x + 176} y2="82" className="flow-line" markerEnd="url(#arrow)" />
            )}
          </g>
        );
      })}
    </svg>
  );
}

export function RiskScaleInfographic() {
  return (
    <svg className="scale-svg" viewBox="0 0 640 110" role="img" aria-label="Risk scale from 0 to 100 with review at 40 and halt at 70">
      <rect x="20" y="40" width="600" height="22" rx="11" className="scale-track" />
      <rect x="20" y="40" width="240" height="22" rx="11" className="scale-low" />
      <rect x="260" y="40" width="200" height="22" rx="0" className="scale-review" />
      <rect x="460" y="40" width="160" height="22" rx="11" className="scale-halt" />
      <line x1="260" y1="30" x2="260" y2="72" className="scale-mark" />
      <line x1="460" y1="30" x2="460" y2="72" className="scale-mark" />
      <text x="260" y="24" textAnchor="middle" className="scale-label">review at 40</text>
      <text x="460" y="24" textAnchor="middle" className="scale-label">halt at 70</text>
      <text x="20" y="92" className="scale-caption">0 continue</text>
      <text x="620" y="92" textAnchor="end" className="scale-caption">100</text>
      <circle className="scale-dot" cx="300" cy="51" r="7" />
    </svg>
  );
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return (
    <section className="fade-in">
      <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P36</span>
        <h1>{page}</h1><p>Score the behaviour of an agent run, explain every score, and act on thresholds.</p></div>
      {page === "About this Project" && (
        <>
          <article className="hero knowledge-hero">
            <div>
              <span className="pill">RUNTIME TRUST / RISK</span>
              <h2>Explain the risk.<br />Then act on it.</h2>
              <p>An agent emits events while it runs. Detectors read the ordered history and score it. The score is
                explainable (weight, score and contribution per detector), it has thresholds, and a run that reaches the halt
                threshold stops accepting events.</p>
            </div>
            <Gauge size={100} strokeWidth={1} />
          </article>
          <div className="card infographic"><h2>From event to action</h2><DetectionFlow /></div>
          <div className="card infographic"><h2>One number, three actions</h2><RiskScaleInfographic />
            <p className="muted">Below review the run continues. At review a person looks at the evidence. At halt the run stops, and an alert records why.</p></div>
          <div className="knowledge-grid">
            <article className="card"><BookOpen className="teal" /><h2>Rules and statistics</h2>
              <p>Loops, bursts, denial streaks and injection markers are rules a reviewer can read. The cost detector uses a robust statistic (median and MAD) so one outlier does not hide itself.</p></article>
            <article className="card"><ShieldCheck className="teal" /><h2>Untrusted by default</h2>
              <p>Tool output is data. Arguments never leave the agent as values, only as digests. Identity comes from the API key, never from event text.</p></article>
            <article className="card"><Layers className="teal" /><h2>Honest about gaps</h2>
              <p>An evaluation that runs out of time is incomplete, and it is never reported as clean. Duplicate sends, lost acknowledgements and changed resends each have a defined answer.</p></article>
            <article className="card"><Code2 className="teal" /><h2>Deterministic replays</h2>
              <p>Labelled fixture streams and replayable scenarios go through the same ingest path as a live agent, so the same input always produces the same score.</p></article>
          </div>
        </>
      )}
      {page === "Term Glossary" && (
        <div className="glossary-grid">
          {glossary.map(([term, definition], index) => (
            <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
              <h2>{term}</h2><p>{definition}</p></article>
          ))}
        </div>
      )}
      {page === "Tools & Frameworks" && (
        <div className="tools-grid">
          {tools.map(([name, description, tag]) => (
            <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
              <h2>{name}</h2><p>{description}</p></article>
          ))}
        </div>
      )}
      {page === "Code Explained" && (
        <>
          <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
            <p>These are allowlisted backend modules, read from the API process. Keys, environment files and fixtures outside the allowlist are never exposed.</p></div></div>
          <div className="tabs" role="tablist" aria-label="Source modules">
            {sourceModules.map((name) => (
              <button key={name} role="tab" aria-selected={module === name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}</button>
            ))}
          </div>
          <div className="code-caption">{moduleCaptions[module]}</div>
          <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
        </>
      )}
    </section>
  );
}
