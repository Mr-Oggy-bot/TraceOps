/// <reference types="vite/client" />
import { useState, useEffect, useRef, Fragment } from "react";
import { createRoot } from "react-dom/client";
import {
  Play,
  Pause,
  RotateCcw,
  SkipBack,
  SkipForward,
  FastForward,
  GitBranch,
  ArrowUpRight,
  Layers,
  FileText,
  Terminal,
  Link2,
  Download,
  Printer,
  Copy,
  Search,
  Database,
  Clock3,
  Scale,
  X,
  ChevronRight,
  GitCommitHorizontal,
  CheckCircle2,
  Users,
  Activity,
  ArrowLeftRight,
  Box,
  BookOpen,
} from "lucide-react";
import mark from "./mark.svg?url";
import data from "./data.json";
import "./style.css";
const repo = "https://github.com/Mr-Oggy-bot/TraceOps";
const issues = [
  "Require an intentional feedback rating",
  "Show a concrete JSONL rejection example",
  "Explain health versus readiness with a working probe",
  "Add a read-only demo preflight",
  "Render the recorded timeline with clickable evidence",
];
const commands = [
  "git clone --branch v0.1.0 --single-branch " + repo + ".git",
  "cd TraceOps",
  "python3 scripts/community.py demo",
];
const tabs = ["Evidence", "Report", "Causality challenge"];
const names = ["done", "inconclusive"];
type Log = (typeof data)[number]["logs"][number];
type Evidence = (typeof data)[number]["evidence"][number];
const time = (s: string) => s.slice(11, 19);
const hash = () => location.hash.slice(1).split("/");
function CopyButton({
  value,
  label = "Copy",
}: {
  value: string;
  label?: string;
}) {
  const [state, set] = useState("");
  return (
    <button
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          set("Copied");
        } catch {
          window.prompt("Copy this text", value);
          set("Select text");
        }
        setTimeout(() => set(""), 1800);
      }}
    >
      <Copy />
      {state || label}
    </button>
  );
}
function App() {
  const [route, setRoute] = useState(hash);
  useEffect(() => {
    const f = () => setRoute(hash());
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  const i = route[0] === "inconclusive" ? 1 : 0;
  return <Console key={i} i={i} route={route[1] || ""} />;
}
function Console({ i, route }: { i: number; route: string }) {
  const {
    incident: a,
    logs,
    report: r,
    evidence,
    window: w,
    deployment: d,
  } = data[i];
  const name = names[i],
    link = location.href.split("#")[0] + "#" + name;
  const [tab, T] = useState(0),
    [service, S] = useState(""),
    [level, L] = useState(""),
    [query, Q] = useState(""),
    [answer, A] = useState(-1);
  const [stage, G] = useState(-1),
    [playing, P] = useState(false),
    [speed, V] = useState(1);
  const dialog = useRef<HTMLDialogElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const log = logs.find((x) => x.id === route);
  const ref = evidence.find(
    (x) => x.source_type === route || x.source.id === route,
  );
  const claim = r.observations.find((x) => x.evidence_id === ref?.evidence_id);
  const rows = logs.filter(
    (x) =>
      (!service || x.service === service) &&
      (!level || x.severity === level) &&
      JSON.stringify(x).toLowerCase().includes(query.toLowerCase()),
  );
  const stages = [
    "Incident selected",
    "Deployment context",
    i ? "Empty log window" : "Evidence population",
    i ? "Review the runbook" : "Mixed outcomes",
    i ? "No qualifying quotations" : "Check both quotations",
    "Review uncertainty",
    "Final report",
  ];
  const notes = [
    a.started_at + " · " + a.impacted_services.join(" and "),
    d.release + " went out two minutes before the incident began.",
    r.summary,
    i
      ? "A runbook describes what to check, but contains no observations."
      : "Errors and successful requests share the release.",
    i
      ? "Without matching logs there is no source to quote."
      : "Both exact quotations resolve to payment logs.",
    r.unknowns[0],
    r.terminal_status + " · " + r.unknowns[1],
  ];
  const go = (path = "") => {
    P(false);
    location.hash = name + (path ? "/" + path : "");
  };
  const jump = () =>
    requestAnimationFrame(() =>
      panel.current?.scrollIntoView({ block: "start" }),
    );
  const show = (t: number) => {
    P(false);
    T(t);
    jump();
  };
  const choose = (s: string) => {
    S(s);
    Q("");
    L("");
    show(0);
  };
  const step = (n: number) => {
    G(n);
    T(n >= 4 ? 1 : 0);
    S("");
    Q("");
    L("");
  };
  const start = () => {
    step(0);
    P(true);
    requestAnimationFrame(() =>
      document.getElementById("replay")?.scrollIntoView({ block: "start" }),
    );
  };
  useEffect(() => {
    if (stage === 4) document.getElementById("replay")?.scrollIntoView();
  }, [stage]);
  useEffect(() => {
    if (!playing) return;
    if (stage >= 6) {
      P(false);
      jump();
      return;
    }
    const id = setTimeout(() => step(stage + 1), 2400 / speed);
    return () => clearTimeout(id);
  }, [stage, playing, speed]);
  const modal = !!(
    log ||
    ref ||
    ["compare", "local", "contribute"].includes(route)
  );
  useEffect(() => {
    if (modal) {
      dialog.current?.showModal();
      dialog.current?.scrollTo(0, 0);
    } else dialog.current?.close();
  }, [modal, route]);
  const inspect = (e: Evidence) =>
    go(e.source_type === "log" ? e.source.id! : e.source_type);
  const refs = (ids: string[]) =>
    ids.map((id) => {
      const e = evidence.find((x) => x.evidence_id === id)!;
      return (
        <button key={id} onClick={() => inspect(e)}>
          {e.source_type === "log"
            ? time("ts" in e.source ? e.source.ts! : "") +
              " " +
              e.source.service
            : e.source_type}
          <ChevronRight />
        </button>
      );
    });
  const quotes = r.observations.map((o) => (
    <button
      className="quote"
      key={o.evidence_id}
      onClick={() =>
        inspect(evidence.find((e) => e.evidence_id === o.evidence_id)!)
      }
    >
      <b className={o.severity}>{o.severity}</b>
      <span>
        “{o.quote}”<small>{o.service} · Exact quotation</small>
      </span>
      <ChevronRight />
    </button>
  ));
  const local = (
    <button onClick={() => go("local")}>
      <Terminal />
      Run the real investigation locally
    </button>
  );
  const contribute = (
    <section>
      <h2>Build TraceOps with me</h2>
      <p>Choose an issue to explore the code or try the full application.</p>
      {issues.map((title, n) => (
        <a key={title} className="issue" href={repo + "/issues/" + (n + 2)}>
          #{n + 2} {title} {[1, 2].includes(n) && <em>Good first issue</em>}
          <ArrowUpRight />
        </a>
      ))}
      <div className="tools">
        {local}
        <a href={repo}>View source</a>
        <a href={repo + "/blob/master/CONTRIBUTING.md"}>
          Contribution guidelines
        </a>
        <a href={repo + "/issues"}>Browse open issues</a>
        <a href={repo + "/issues/new?template=bug_report.yml"}>Report a bug</a>
        <a href={repo + "/releases/tag/v0.1.0"}>Developer preview</a>
      </div>
    </section>
  );
  const report = (
    <article>
      <div className="line">
        <h2>Investigation report</h2>
        <em>{r.terminal_status}</em>
      </div>
      <p>
        {r.summary}{" "}
        {i
          ? "No supported observations."
          : "DONE means the workflow completed with supported observations. Root cause remains unverified."}
      </p>
      <p>Confidence · {r.confidence_level}</p>
      {quotes}
      <h3>Hypothesis</h3>
      {r.primary_hypothesis?.statement || "No supported diagnosis."}
      {refs(r.primary_hypothesis?.evidence_ids || [])}
      {r.alternative_hypotheses.map((x) => (
        <p key={x.statement}>
          Alternative · {x.statement} {refs(x.evidence_ids)}
        </p>
      ))}
      {r.contradictions.map((x) => (
        <div key={x.note}>
          <h3>Conflicting evidence</h3>
          {x.note}
          <div className="tools">{refs(x.evidence_ids)}</div>
        </div>
      ))}
      <h3>Unknowns & limitations</h3>
      <ul>
        {r.unknowns.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
      <h3>Verification steps</h3>
      <ol>
        {r.verification_steps.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ol>
      <h3>Recorded execution · UTC</h3>
      <code>
        {r.investigation_id}
        <br />
        {r.created_at} → {r.completed_at}
      </code>
      <p>{r.usage.map((x) => x.phase + " · " + x.status).join(" → ")}</p>
      <div className="tools">
        <a download href={"/TraceOps/" + name + ".md"}>
          <Download />
          Original Markdown
        </a>
        <button onClick={() => (T(1), window.print())}>
          <Printer />
          Print / Save as PDF
        </button>
        <a href={repo + "/blob/v0.1.0/docs/examples/" + name + ".md"}>
          GitHub export ↗
        </a>
      </div>
    </article>
  );
  return (
    <>
      <header>
        <nav>
          <strong>
            <img src={mark} alt="" />
            TraceOps
          </strong>
          <span className="desktop">/　 Investigation playground</span>
          <div className="spring" />
          <button onClick={() => go("compare")}>
            <ArrowLeftRight />
            Compare
          </button>
          <button className="desktop" onClick={() => go("contribute")}>
            <Users />
            Contribute
          </button>
          <a href={repo}>
            <GitBranch />
            GitHub
            <ArrowUpRight />
          </a>
        </nav>
      </header>
      <main>
        <div className="top line">
          <div className="switch">
            {data.map((item, n) => (
              <button
                key={n}
                aria-pressed={n === i}
                onClick={() => (location.hash = names[n])}
              >
                <span className={"dot d" + n} />
                {n ? "Missing logs" : "Checkout failures"}
                <small>{time(item.incident.started_at).slice(0, 5)}</small>
              </button>
            ))}
          </div>
          <div className="tools">
            <button
              aria-label="Copy scenario link"
              onClick={async (e) => {
                const b = e.currentTarget;
                try {
                  await navigator.clipboard.writeText(link);
                  b.dataset.copied = "yes";
                  setTimeout(() => delete b.dataset.copied, 1600);
                } catch {
                  prompt("Copy link", link);
                }
              }}
            >
              <Link2 />
              <span className="desktop">Share</span>
            </button>
            <button
              title="Reset playground"
              aria-label="Reset playground"
              onClick={() => (
                history.replaceState(null, "", location.pathname),
                location.reload()
              )}
            >
              <RotateCcw />
            </button>
          </div>
        </div>
        <section className="hero">
          <div>
            <div className="eyebrow">
              <Activity /> RECORDED PLAYGROUND　·　SYNTHETIC DATA
            </div>
            <h1>{i ? "The logs went quiet." : "Checkout is failing."}</h1>
            <p>
              {i
                ? "A release and a runbook remain. What can you conclude without logs?"
                : "A deployment went out two minutes earlier. Did it cause the incident?"}
            </p>
            <div className="meta">
              <span title={a.id}>INC-{a.id.slice(0, 8)}</span> · 18 Jan 2026{" "}
              {" · "}
              {time(a.started_at)} UTC ·{" "}
              <b className={i ? "amber" : "INFO"}>{r.terminal_status}</b>
            </div>
            <div className="tools">
              <button className="primary" onClick={start}>
                <Play fill="currentColor" />
                Investigate incident
              </button>
              <button onClick={() => show(0)}>
                <Database />
                Explore evidence
              </button>
            </div>
          </div>
          <div className="map">
            <svg
              viewBox="0 0 440 190"
              aria-label="Deployment and impacted services"
              role="img"
            >
              <defs>
                <pattern
                  id="dots"
                  width="14"
                  height="14"
                  patternUnits="userSpaceOnUse"
                >
                  <circle cx="1" cy="1" r="1" fill="#324150" />
                </pattern>
                <g id="cube" stroke="currentColor">
                  <path d="M-38 0v14L0 35l38-21V0" fill="#102637" />
                  <path d="M0 21v14" />
                  <path
                    d="M-38 0 0-21 38 0 0 21Z"
                    fill="currentColor"
                    fillOpacity=".19"
                  />
                  <path d="M-30 9l10 6" strokeWidth="3" />
                </g>
              </defs>
              <rect width="440" height="190" fill="url(#dots)" />
              <g fill="none" stroke="#46dbe6" strokeDasharray="5 4">
                <path d="M83 88H148L215 49H285M148 88l84 50h93" />
              </g>
              {[
                [76, 82, "release " + d.release],
                [277, 39, "checkout"],
                [332, 120, "payment"],
              ].map(([x, y, label], n) => (
                <g
                  key={n}
                  transform={"translate(" + x + " " + y + ")"}
                  color={n === 0 ? "#57dfec" : i ? "#efbd70" : "#ff827d"}
                >
                  <use href="#cube" />
                  <use href="#cube" y="-10" />
                  <text textAnchor="middle" y="54" fill="#d4e0eb" fontSize="13">
                    {label}
                  </text>
                </g>
              ))}
            </svg>
          </div>
        </section>

        {stage >= 0 && (
          <section id="replay" className="card flash">
            <div className="line">
              <h2>Illustrative replay · {stage + 1}/7</h2>
              <small>Presentation timing · No live model</small>
            </div>
            <progress max="7" value={stage + 1} />
            <p aria-live="polite">
              <b>{stages[stage]}</b>　{notes[stage]}
            </p>
            <div className="tools">
              <button
                disabled={!stage}
                onClick={() => {
                  P(false);
                  step(stage - 1);
                }}
              >
                <SkipBack />
                Back
              </button>
              <button
                onClick={() => {
                  if (stage === 6) step(0);
                  P(!playing);
                }}
              >
                {playing ? <Pause /> : <Play />}
                {playing ? "Pause" : stage === 6 ? "Play again" : "Resume"}
              </button>
              <button
                disabled={stage === 6}
                onClick={() => {
                  P(false);
                  step(stage + 1);
                }}
              >
                Next
                <SkipForward />
              </button>
              <button onClick={start}>Restart</button>
              <select
                aria-label="Replay speed"
                value={speed}
                onChange={(e) => V(+e.target.value)}
              >
                {[0.5, 1, 2].map((n) => (
                  <option value={n} key={n}>
                    {n}×
                  </option>
                ))}
              </select>
              <button
                onClick={() => {
                  step(6);
                  show(1);
                }}
              >
                Skip to report
                <FastForward />
              </button>
            </div>
          </section>
        )}
        <div className="grid">
          <section
            className={"card " + ([1, 3].includes(stage) ? "flash" : "")}
          >
            <div className="line">
              <h2>
                <Clock3 />
                Incident timeline
              </h2>
              <small>UTC · {i ? "01" : "00"}:00 onset</small>
            </div>
            <div className="track">
              <button className="dep" onClick={() => go("deployment")}>
                <GitCommitHorizontal />
                {d.release} deployed
              </button>
              <div className="onset">Incident</div>
              {["checkout", "payment"].map((s, n) => (
                <div key={s} className="lane" style={{ top: 51 + n * 38 }}>
                  <label>{s}</label>
                  {logs
                    .filter((l) => l.service === s)
                    .map((l) => (
                      <button
                        key={l.id}
                        onClick={() => go(l.id)}
                        aria-label={
                          time(l.ts) + " " + l.service + " " + l.severity
                        }
                        title={time(l.ts) + " " + l.message}
                        className={"tick " + l.severity}
                        style={{
                          left:
                            31.6 +
                            ((Date.parse(l.ts) - Date.parse(a.started_at)) /
                              60000) *
                              11.8 +
                            "%",
                        }}
                      />
                    ))}
                </div>
              ))}
              {i && <strong className="silent">No matching logs</strong>}
              <div className="ticks">
                {[-2, 0, 2, 4, 6].map((n) => (
                  <small key={n} style={{ left: 8 + (n + 2) * 11.8 + "%" }}>
                    {n > 0 ? "+" : ""}
                    {n}m
                  </small>
                ))}
              </div>
            </div>
            <div className="line foot">
              <span>First 6 min · {logs.length} fixture logs</span>
              <button onClick={() => go("events")}>
                Event details <ChevronRight />
              </button>
            </div>
          </section>
          <section className={"card " + (stage === 2 ? "flash" : "")}>
            <div className="line">
              <h2>
                <Layers />
                Service breakdown
              </h2>
              <small>{logs.length} logs</small>
            </div>
            {i ? (
              <p>
                No incident logs qualify for either service. Deployment and
                runbook context remain available.
              </p>
            ) : (
              r.service_counts.map((g) => (
                <button
                  aria-pressed={service === g.service}
                  className="bars"
                  key={g.service}
                  onClick={() => choose(service === g.service ? "" : g.service)}
                >
                  <span className="line">
                    {g.service}
                    <small>
                      {g.ERROR} error · {g.INFO} info
                    </small>
                  </span>
                  <span className="bar">
                    <span style={{ width: (g.ERROR / g.total) * 100 + "%" }} />
                  </span>
                  <span className="sr">
                    {g.ERROR} ERROR {g.INFO} INFO
                  </span>
                </button>
              ))
            )}
            <div className="line foot">
              <span>
                <b className="ERROR">●</b>{" "}
                {logs.filter((l) => l.severity === "ERROR").length} Error　　{" "}
                <b className="INFO">●</b>{" "}
                {logs.filter((l) => l.severity === "INFO").length} Info
              </span>
              <button onClick={() => go("aggregate")}>
                Source <ChevronRight />
              </button>
            </div>
          </section>
        </div>
        <div ref={panel} className="workspace">
          <div className="tabs">
            {tabs.map((t, n) => (
              <button key={t} aria-pressed={tab === n} onClick={() => show(n)}>
                {n === 0 ? <Database /> : n === 1 ? <FileText /> : <Scale />}
                {t}
              </button>
            ))}
          </div>
          {tab === 0 ? (
            <section className="card list">
              <div className="tools filters">
                <label>
                  <Search />
                  <input
                    aria-label="Search logs"
                    placeholder="Search logs…"
                    value={query}
                    onChange={(e) => Q(e.target.value)}
                  />
                </label>
                <select
                  aria-label="Service"
                  value={service}
                  onChange={(e) => S(e.target.value)}
                >
                  <option value="">All services</option>
                  <option>checkout</option>
                  <option>payment</option>
                </select>
                <select
                  aria-label="Severity"
                  value={level}
                  onChange={(e) => L(e.target.value)}
                >
                  <option value="">All levels</option>
                  <option>ERROR</option>
                  <option>INFO</option>
                </select>
                <small aria-live="polite">
                  {rows.length} / {logs.length} logs
                </small>
              </div>
              <p>
                {i
                  ? "No logs qualify in this window. There is no message to quote. Check collection health, request traces and service coverage before drawing conclusions."
                  : "12 fixture logs · 4 sampled in the export · 2 quoted. Select a row to inspect its source."}
              </p>
              {rows.map((l) => (
                <button key={l.id} className="row" onClick={() => go(l.id)}>
                  <code>{time(l.ts)}</code>
                  <b className={l.severity}>{l.severity}</b>
                  <span>{l.service}</span>
                  <span>{l.message}</span>
                  <small>
                    {r.observations.some((o) => o.evidence_id.endsWith(l.id))
                      ? "Quoted"
                      : evidence.some((e) => e.source.id === l.id)
                        ? "Sampled"
                        : "Fixture"}
                  </small>
                  <ChevronRight />
                </button>
              ))}
              {!i && !rows.length && (
                <button onClick={() => choose("")}>
                  No matches · Clear filters
                </button>
              )}
              <div className="tools">
                <button onClick={() => go("deployment")}>
                  Deployment {d.release}
                </button>
                <button onClick={() => go("document")}>Checkout runbook</button>
                <button onClick={() => show(1)}>View report →</button>
              </div>
            </section>
          ) : tab === 1 ? (
            <section className={"card " + (stage >= 4 ? "flash" : "")}>
              {report}
            </section>
          ) : (
            <section className="card">
              <small>Learning exercise · Separate from recorded output</small>
              <h2>
                {i
                  ? "Can an empty log window prove recovery?"
                  : "A deployment preceded checkout failures. Does that prove it caused the incident?"}
              </h2>
              <p>
                {i
                  ? "Deployment context is available, but neither service has matching logs."
                  : "The deployment preceded incident onset by two minutes. The first recorded error came 90 seconds after onset."}
              </p>
              {(i
                ? [
                    "Yes, service recovered",
                    "No, service is still down",
                    "There is insufficient evidence",
                  ]
                : [
                    "Yes, the deployment caused it",
                    "No, the deployment is unrelated",
                    "There is insufficient evidence",
                  ]
              ).map((x, n) => (
                <button
                  className="choice"
                  key={x}
                  aria-pressed={answer === n}
                  onClick={() => A(n)}
                >
                  {x}
                </button>
              ))}
              {answer >= 0 && (
                <div aria-live="polite">
                  <h3>
                    {answer === 2
                      ? "Exactly. The evidence is insufficient."
                      : "That goes beyond the evidence."}
                  </h3>
                  <p>
                    {i
                      ? "Missing logs can reflect a collection gap. Look for request counts, traces and independent health signals."
                      : "Timing alone cannot establish cause. Success does not rule out a partial failure. Compare the two exact observations and revise your choice at any time."}
                  </p>
                  {quotes}
                </div>
              )}
              <button onClick={() => show(0)}>Explore evidence</button>
            </section>
          )}
        </div>
        <footer>
          <strong>Recorded synthetic data · No live backend or AI</strong>
          <button onClick={() => go("contribute")}>
            Build TraceOps with me <ArrowUpRight />
          </button>
          {local}
        </footer>
      </main>
      <dialog
        aria-labelledby="title"
        ref={dialog}
        onCancel={(e) => {
          e.preventDefault();
          go();
        }}
      >
        <div className="line">
          <small id="title">
            {name.toUpperCase()} / {log || ref ? "PROVENANCE" : "PLAYGROUND"}
          </small>
          <button aria-label="Close" onClick={() => go()}>
            <X />
          </button>
        </div>
        {route === "compare" ? (
          <>
            <h2>Compare investigations</h2>
            <div className="compare">
              {data.map((item, n) => (
                <div key={n}>
                  <b>{item.report.terminal_status}</b>
                  <p>{time(item.incident.started_at)} UTC</p>
                  <p>{item.report.summary}</p>
                  <p>
                    {n
                      ? "Context only. Missing logs cannot show recovery."
                      : "Mixed outcomes. Cause remains unverified."}
                  </p>
                  <button onClick={() => (location.hash = names[n])}>
                    Open →
                  </button>
                </div>
              ))}
            </div>
          </>
        ) : route === "contribute" ? (
          contribute
        ) : route === "local" ? (
          <>
            <h2>Run the real investigation locally</h2>
            <p>
              Use Git, Python 3.12 and Docker Compose v2 with Linux containers.
              The first build needs internet. On Windows use python instead of
              python3.
            </p>
            {commands.map((x) => (
              <p key={x}>
                <code>{x}</code> <CopyButton value={x} />
              </p>
            ))}
            <a href={repo + "/blob/master/docs/DEMO.md"}>
              Full setup and shutdown guide ↗
            </a>
          </>
        ) : route === "events" ? (
          <>
            <h2>Export timeline · UTC</h2>
            <p>
              Incident {a.started_at} → {a.ended_at}
            </p>
            <p>
              Query window [{w.start}, {w.end})
            </p>
            {r.timeline.map((x) => (
              <button
                key={x.evidence_id}
                className="choice"
                onClick={() =>
                  inspect(
                    evidence.find((e) => e.evidence_id === x.evidence_id)!,
                  )
                }
              >
                {x.timestamp} ·{" "}
                {
                  evidence.find((e) => e.evidence_id === x.evidence_id)
                    ?.source_type
                }{" "}
                →
              </button>
            ))}
            <h3>Later investigation</h3>
            {r.created_at}
            <p>{r.usage.map((x) => x.phase + " · " + x.status).join(" → ")}</p>
            {r.completed_at}
          </>
        ) : (
          (ref || log) && (
            <>
              <h2>
                {log ? log.service + " · " + log.severity : ref?.source_type}
              </h2>
              <p>
                {log?.ts || ref?.source.deployed_at || ref?.source.available_at}{" "}
                {log && " · " + log.release}
              </p>
              <small>
                {ref
                  ? "Recorded export · SHA-256 checked"
                  : "Public fixture only · Outside export sample"}
              </small>
              <pre>
                {claim ? (
                  <mark>{claim.quote}</mark>
                ) : (
                  ref?.excerpt || log?.message
                )}
              </pre>
              {claim && (
                <p>
                  Exact quotation ·{" "}
                  {claim.truncated ? "Truncated" : "Full excerpt"} · Causality
                  unverified
                </p>
              )}
              <h3>{ref ? "Evidence identifier" : "Fixture record ID"}</h3>
              <code>{ref?.evidence_id || log?.id}</code>
              <div className="tools">
                <CopyButton
                  value={ref?.evidence_id || log!.id}
                  label="Copy ID"
                />
                <CopyButton value={link + "/" + route} label="Copy link" />
              </div>
              {ref && (
                <>
                  <h3>Excerpt SHA-256</h3>
                  <code>{ref.excerpt_sha256}</code>
                </>
              )}
              <details>
                <summary>Full source context</summary>
                <pre>{JSON.stringify(ref || log, null, 2)}</pre>
              </details>
              <a
                href={
                  repo +
                  "/blob/v0.1.0/" +
                  (ref
                    ? "docs/examples/" + name + ".md"
                    : "scripts/scenario.py")
                }
              >
                View source on GitHub ↗
              </a>
              {claim && (
                <button
                  onClick={() => {
                    go();
                    show(1);
                  }}
                >
                  Back to report
                </button>
              )}
            </>
          )
        )}
      </dialog>
      <div className="print">{report}</div>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
