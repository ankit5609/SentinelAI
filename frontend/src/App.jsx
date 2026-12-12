import React, { useEffect, useRef, useState } from "react";
import {
  Play,
  ChevronRight,
  ArrowRight,
  ArrowLeft,
  X,
  ChevronDown,
  Database,
  Server,
  Box,
  Radio,
  Clock3,
  FlaskConical,
  BookOpen,
  FileSearch,
  Activity,
  Search,
} from "lucide-react";
import { sample, incidents, scenarios } from "./sample";
import { Metrics, Timeline, Severity, time, score } from "./Charts";

import { Start, FileInput, Connect, Access } from "./Start";
const base = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");
const demoOnly =
  import.meta.env.VITE_DEMO_ONLY === "true" ||
  (!base && location.hostname.endsWith(".vercel.app"));
const pages = [
  "Overview",
  "Incidents",
  "Log analyzer",
  "Benchmarks",
  "Dashboard",
  "Connect my application",
];
const empty = {
  total_logs_processed: 0,
  anomaly_windows_detected: 0,
  psi_score: 0,
  latency_ms: { p95: 0 },
};
let credential = "";
async function api(path, data, token = credential, signal) {
  const r = await fetch(base + "/api/" + path, {
    method: data ? "POST" : "GET",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
    body: data ? JSON.stringify(data) : undefined,
    signal,
  });
  if (!r.ok)
    throw Error(
      r.status === 401
        ? "Dashboard key required."
        : r.status === 422
          ? "Check the line lengths and source name."
          : "Request failed (" + r.status + ").",
    );
  return r.json();
}
function Modal({ close, children }) {
  const ref = useRef();
  useEffect(() => {
    const d = ref.current;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <article>
        <button className="close" aria-label="Close" onClick={close}>
          <X size={19} />
        </button>
        {children}
      </article>
    </dialog>
  );
}
function Detail({ row, step }) {
  const r = row.rca;
  return (
    <>
      {step == null && (
        <>
          <h2>{r?.category || "Window details"}</h2>
          <p>
            {new Date(row.timestamp).toLocaleString()} · Score {score(row)} ·{" "}
            {r?.severity || (row.window?.is_anomaly ? "Anomaly" : "Normal")}
          </p>
        </>
      )}
      {(step == null || step === 0) && (
        <>
          {row.window?.stats && (
            <p>
              {row.source && row.source + " · "}Error rate{" "}
              {Math.round(row.window.stats.error_ratio * 100)}% · Unseen
              templates{" "}
              {Math.round(row.window.stats.unseen_template_ratio * 100)}% · LSTM
              loss {row.window.lstm_autoencoder.reconstruction_loss} (threshold{" "}
              {row.window.lstm_autoencoder.threshold})
            </p>
          )}
          <h3>{row.window?.raw_logs ? "Log window" : "Log evidence"}</h3>
          <pre>
            {(row.window?.raw_logs || r?.evidence_log_lines || []).join("\n")}
          </pre>
        </>
      )}
      {r && (step == null || step === 1) && (
        <>
          <h3>Likely cause</h3>
          <p>{r.root_cause}</p>
          {r.cited_runbooks.map((book) => (
            <div key={book} className="book">
              <BookOpen size={17} />
              {book.replaceAll("_", " ")}
            </div>
          ))}
        </>
      )}
      {r && (step == null || step === 2) && (
        <>
          <h3>Recommended actions</h3>
          <ol>
            {r.remediation_steps.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ol>
          {r.model_used && (
            <p>
              {r.model_used} · Citation match{" "}
              {Math.round(r.grounding_score * 100)}%
            </p>
          )}
        </>
      )}
    </>
  );
}
function Demo({ finish, live }) {
  const [step, set] = useState(0);
  const info = [
    [
      "Detect the spike",
      "SentinelAI groups logs into windows and scores each one. At 13:57, a payments database scored 0.96 out of 1. Here are the lines that explain the spike.",
    ],
    [
      "Trace the failure",
      "The system searches operations runbooks using keywords and meaning. The lock error points to a PostgreSQL deadlock.",
    ],
    [
      "Plan the recovery",
      "The matched runbook suggests two actions for the operator. SentinelAI leaves the decision to the engineer.",
    ],
  ];
  return (
    <>
      <small className="eyebrow">Sample walkthrough · {step + 1} of 3</small>
      <div className="progress">
        {info.map((_, i) => (
          <i className={i <= step ? "done" : ""} key={i} />
        ))}
      </div>
      <h1>{info[step][0]}</h1>
      <p>{info[step][1]}</p>
      {step === 0 && (
        <div className="strip">
          {sample.slice(100).map((r, i) => (
            <span
              key={i}
              style={{ height: score(r) * 100 + "%" }}
              className={r.window.is_anomaly ? "red" : ""}
            />
          ))}
        </div>
      )}
      <Detail row={incidents[0]} step={step} />
      <footer>
        {step > 0 && (
          <button className="btn" onClick={() => set(step - 1)}>
            <ArrowLeft />
            Back
          </button>
        )}
        <button
          className="btn primary"
          onClick={() => (step < 2 ? set(step + 1) : finish())}
        >
          {["Find root cause", "View actions", "Explore dashboard"][step]}
          <ArrowRight />
        </button>
      </footer>
      {step === 2 && live && (
        <button className="link" onClick={live}>
          Try a live simulation instead
        </button>
      )}
    </>
  );
}

export default function App() {
  const [unlocked, grant] = useState(false);
  const [onlyAlerts, filterAlerts] = useState(false);
  const [progress, report] = useState("");
  const cancel = useRef();
  const [diagnose, allow] = useState(true);
  const lines = () =>
    logs
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean);
  async function unlock(key) {
    const snapshot = await api("metrics", null, key);
    credential = key;
    read(snapshot);
    grant(true);
    mode(false);
  }
  const [results, setResults] = useState([]);
  function changeLogs(text) {
    type(text);
    setResults([]);
    warn("");
    report("");
  }
  const [page, go] = useState(
      !demoOnly && location.pathname === "/api/ingest" ? 5 : 4,
    ),
    [isSample, preview] = useState(true),
    [modal, show] = useState(null);
  const [archive, save] = useState([]),
    [stream, update] = useState([]),
    [metrics, read] = useState(null);
  const [online, connect] = useState(false),
    [busy, wait] = useState(false),
    [error, warn] = useState("");
  const [query, search] = useState(""),
    [severity, select] = useState("All"),
    [logs, type] = useState("");
  const [scenario, choose] = useState("postgres_deadlock"),
    [auto, run] = useState(false);
  const [range, limit] = useState(120);
  const live = metrics?.live_telemetry || empty;
  function nav(i) {
    if (i !== 0) run(false);
    warn("");
    go(i);
    select("All");
    search("");
    show(null);
    window.scrollTo(0, 0);
  }
  function mode(v) {
    preview(v);
    run(false);
    warn("");
    search("");
    select("All");
  }
  function refresh() {
    api("metrics")
      .then(read)
      .catch(() => read(null));
    api("incidents")
      .then((x) => save(x.incidents))
      .catch(() => {});
  }
  function record(msg) {
    if (!msg.window) return;
    const row = { ...msg, timestamp: new Date().toISOString() };
    update((old) =>
      old.some((r) => r.event_id === row.event_id)
        ? old
        : [...old.slice(-119), row],
    );
    if (msg.metrics) read((m) => ({ ...m, live_telemetry: msg.metrics }));
    if (msg.rca)
      api("incidents")
        .then((x) => save(x.incidents))
        .catch(() => {});
  }
  useEffect(() => {
    if (demoOnly) {
      import("./benchmarks.json").then(({ default: data }) =>
        read({ offline_benchmarks: data }),
      );
      return;
    }
    if (!unlocked) {
      api("benchmarks")
        .then((data) => read((m) => ({ ...m, offline_benchmarks: data })))
        .catch(() => {});
      return;
    }
    let closed = false,
      ws,
      timer;
    function start() {
      refresh();
      ws = new WebSocket(
        (base || location.origin).replace(/^http/, "ws") + "/ws/logs",
      );
      ws.onopen = () => ws.send(credential);
      ws.onmessage = (e) => {
        const msg = JSON.parse(e.data);
        if (msg.event === "connected") connect(true);
        if (msg.event === "window_scored") record(msg);
      };
      ws.onclose = () => {
        connect(false);
        if (!closed) timer = setTimeout(start, 5000);
      };
    }
    start();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws.close();
    };
  }, [unlocked]);
  async function execute(kind, automatic = false) {
    wait(true);
    warn("");
    try {
      if (kind === "custom") {
        const input = lines();
        if (input.some((line) => line.length > 8192))
          throw Error(
            "A line exceeds 8,192 characters. Split long entries first.",
          );
        if (new Blob([logs]).size > 1048576)
          throw Error("Choose up to 1 MB per analysis.");
        cancel.current = new AbortController();
        const batch = [];
        setResults([]);
        filterAlerts(false);
        for (let i = 0; i < input.length; i += 200) {
          report(
            "Processing lines " +
              (i + 1) +
              "–" +
              Math.min(i + 200, input.length) +
              " of " +
              input.length,
          );
          const data = await api(
            "analyze",
            { logs: input.slice(i, i + 200), run_rca: diagnose },
            credential,
            cancel.current.signal,
          );
          if (!data.results.length) throw Error("No windows returned.");
          const rows = data.results.map((r, j) => ({
            ...r,
            timestamp: new Date().toISOString(),
            event_id: Date.now() + "-" + i + "-" + j,
          }));
          batch.push(...rows);
          update((old) => [...old, ...rows].slice(-120));
          setResults([...batch]);
        }
        report(
          input.length +
            " lines processed. Select a window below to inspect it.",
        );
        mode(false);
        document
          .querySelector(".results")
          ?.scrollIntoView({ behavior: "smooth" });
      } else {
        const result = await api("simulate", { scenario: kind });
        record(result);
        if (!automatic) {
          mode(false);
          nav(0);
          show({ ...result, timestamp: new Date().toISOString() });
        }
      }
      refresh();
    } catch (err) {
      if (kind === "custom")
        report("Analysis incomplete. Only completed batches are shown.");
      warn(
        err.name === "AbortError"
          ? "Stopped waiting. The current batch may finish on the server."
          : err.message,
      );
      run(false);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    if (!auto || busy) return;
    const t = setTimeout(
      () => execute(Math.random() < 0.3 ? scenario : "normal", true),
      3000,
    );
    return () => clearTimeout(t);
  }, [auto, busy, scenario]);
  const rows = isSample ? sample : stream;
  const saved = isSample ? incidents : archive;
  const matches = saved.filter(
    (r) =>
      (severity === "All" ||
        r.rca.severity.toLowerCase() === severity.toLowerCase()) &&
      JSON.stringify(r).toLowerCase().includes(query.toLowerCase()),
  );
  const close = () => {
    show(null);
    warn("");
  };
  const sim = () => {
    run(false);
    warn("");
    show("sim");
  };
  const bench = metrics?.offline_benchmarks;
  return (
    <>
      <header>
        <div className={demoOnly ? "wrap bar basic" : "wrap bar"}>
          <button className="brand" onClick={() => nav(4)}>
            <img
              src="/assets/sentinel-volt.svg"
              width="35"
              height="35"
              alt=""
            />
            SentinelAI
          </button>
          <nav>
            {(demoOnly ? [4, 0, 1, 3] : [4, 0, 1, 2, 5, 3]).map((i) => (
              <button
                key={i}
                className={page === i ? "current" : ""}
                onClick={() => nav(i)}
              >
                {i === 5 ? "Connect" : pages[i]}
              </button>
            ))}
          </nav>
          {unlocked && (
            <button className="lock" onClick={() => location.reload()}>
              Lock
            </button>
          )}
          <button
            className="btn primary"
            onClick={() => {
              run(false);
              show("demo");
            }}
          >
            <Play fill="currentColor" />
            Play demo
          </button>
        </div>
      </header>
      <main className="wrap">
        {page === 4 ? (
          <Start
            demoOnly={demoOnly}
            key={String(isSample)}
            online={online}
            live={!isSample}
            stream={stream}
            archive={archive}
            inspect={show}
            nav={nav}
            demo={() => show("demo")}
          />
        ) : (
          <div className="heading between">
            <div>
              <h1>{page === 0 ? "System overview" : pages[page]}</h1>
              <p>
                {
                  [
                    "Monitor log activity and investigate anomalies.",
                    "Search diagnoses and review recommended actions.",
                    "Paste or upload logs, review the text, then send it for analysis.",
                    "Saved evaluation results for anomaly detection and runbook retrieval.",
                    "",
                    "Send application logs to SentinelAI over HTTP.",
                  ][page]
                }
              </p>
            </div>
            {!demoOnly && page < 2 && (
              <div className="tools">
                <label className="control">
                  <i className={isSample ? "gold" : online ? "" : "red"} />
                  <select
                    aria-label="Data source"
                    value={isSample ? "sample" : "live"}
                    onChange={(e) =>
                      e.target.value === "live" && !unlocked
                        ? nav(5)
                        : mode(e.target.value === "sample")
                    }
                  >
                    <option value="sample">Sample data</option>
                    <option value="live">
                      {online ? "Live data" : "Live · offline"}
                    </option>
                  </select>
                  <ChevronDown />
                </label>
                {!isSample && (
                  <button className="btn" onClick={() => run(!auto)}>
                    <Radio />
                    {auto ? "Stop stream" : "Auto stream"}
                  </button>
                )}
                <button className="btn" onClick={unlocked ? sim : () => nav(5)}>
                  <FlaskConical />
                  {unlocked ? "Simulate" : "Unlock simulations"}
                </button>
              </div>
            )}
          </div>
        )}
        {!unlocked && (page === 2 || page === 5) && <Access unlock={unlock} />}
        {page === 5 && (
          <Connect
            stream={stream}
            unlocked={unlocked}
            base={base}
            online={online}
            open={() => {
              mode(false);
              nav(0);
            }}
            send={async (source) => {
              const result = await api("ingest", {
                source,
                logs: Array.from(
                  { length: 20 },
                  (_, i) =>
                    "INFO Gateway: test request " +
                    (i + 1) +
                    " completed status=200",
                ),
              });
              record(result);
              refresh();
              return result;
            }}
          />
        )}
        {error && !modal && <p role="alert">{error}</p>}
        {page === 0 && (
          <>
            <Metrics live={isSample ? null : live} />
            <div className="charts">
              <div className="chartwrap">
                <label className="control range">
                  <Clock3 />
                  <select
                    aria-label="Timeline range"
                    value={range}
                    onChange={(e) => limit(+e.target.value)}
                  >
                    {[120, 60, 30].map((n) => (
                      <option key={n} value={n}>
                        {isSample
                          ? n === 120
                            ? "Last hour"
                            : "Last " + n / 2 + " min"
                          : n + " windows"}
                      </option>
                    ))}
                  </select>
                  <ChevronDown />
                </label>
                <Timeline rows={rows.slice(-range)} inspect={show} />
              </div>
              <Severity
                rows={saved}
                filter={(s) => {
                  nav(1);
                  select(s);
                }}
              />
            </div>
          </>
        )}
        {page < 2 && (
          <section className="table">
            <div className="between">
              <h2>{page ? "Incident history" : "Recent incidents"}</h2>
              {page === 0 ? (
                <button className="link" onClick={() => nav(1)}>
                  View all <ArrowRight />
                </button>
              ) : (
                <div className="tools">
                  <label className="control">
                    <Search />
                    <input
                      placeholder="Search incidents"
                      value={query}
                      onChange={(e) => search(e.target.value)}
                    />
                  </label>
                  <label className="control">
                    <select
                      aria-label="Severity"
                      value={severity}
                      onChange={(e) => select(e.target.value)}
                    >
                      {["All", "Critical", "High", "Medium", "Low"].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                    <ChevronDown />
                  </label>
                </div>
              )}
            </div>
            <div className="row labels">
              <span>Incident</span>
              <span>Severity</span>
              <span>Score</span>
              <span>{isSample ? "Time" : "Detected"}</span>
            </div>
            {matches.slice(0, page ? 500 : 5).map((r, i) => {
              const Icon =
                {
                  "payments-db": Database,
                  "session-cache": Server,
                  "order-worker": Box,
                  "billing-events": Radio,
                }[r.service] || Activity;
              return (
                <button className="row" key={r.id || i} onClick={() => show(r)}>
                  <span>
                    <em>
                      <Icon size={18} />
                    </em>
                    <span>
                      {r.rca.category}
                      {(r.service || r.source) && (
                        <small>{r.service || r.source}</small>
                      )}
                      <small className="mobileTime">
                        {isSample
                          ? time(r.timestamp)
                          : new Date(r.timestamp).toLocaleString()}
                      </small>
                    </span>
                  </span>
                  <span>
                    <b className={"badge " + r.rca.severity.toLowerCase()}>
                      <i />
                      {r.rca.severity.toLowerCase()}
                    </b>
                  </span>
                  <span>{score(r).toFixed(2)}</span>
                  <span>
                    {isSample
                      ? time(r.timestamp)
                      : new Date(r.timestamp).toLocaleString()}
                  </span>
                  <ChevronRight size={17} />
                </button>
              );
            })}
            {!matches.length && (
              <div className="empty">
                <FileSearch />
                No matching incidents
              </div>
            )}
          </section>
        )}
        {page === 2 && (
          <section>
            <div className="between">
              <h2>Raw logs</h2>
              <button
                className="link"
                disabled={busy}
                onClick={() => changeLogs("")}
              >
                Clear
              </button>
            </div>
            <p>
              Use sanitized logs only. Reports may retain evidence and
              configured OpenRouter accounts may process it externally.
            </p>
            <FileInput disabled={busy} change={changeLogs} />
            <p>
              Choosing a file replaces the text below. Nothing is sent until you
              click Analyze logs. Files are scored in batches of 200 lines.
              Disable diagnoses for faster scoring of large files.
            </p>
            <div className="between options">
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={diagnose}
                  onChange={(e) => allow(e.target.checked)}
                />{" "}
                Generate and save diagnoses
              </label>
              <small>
                {lines().length} lines · 8,192 characters max per line
              </small>
            </div>
            <textarea
              disabled={busy}
              aria-label="Raw logs"
              value={logs}
              onChange={(e) => changeLogs(e.target.value)}
              placeholder="Paste one log entry per line"
            />
            <div className="between">
              <button
                className="link"
                disabled={busy}
                onClick={() =>
                  changeLogs(incidents[0].window.raw_logs.join("\n"))
                }
              >
                Load example
              </button>
              <button
                disabled={!unlocked || busy || !logs.trim()}
                className="btn primary"
                onClick={() => execute("custom")}
              >
                {busy
                  ? "Analyzing…"
                  : unlocked
                    ? "Analyze logs"
                    : "Unlock to analyze"}
                <ArrowRight />
              </button>
            </div>
          </section>
        )}
        {page === 2 && progress && (
          <p role="status">
            {progress}{" "}
            {busy && (
              <button className="link" onClick={() => cancel.current?.abort()}>
                Cancel
              </button>
            )}
          </p>
        )}
        {page === 2 && results.length > 0 && (
          <section className="results">
            <h2>
              {results.length} windows ·{" "}
              {results.filter((r) => r.window.is_anomaly).length} flagged
            </h2>
            <label>
              <input
                type="checkbox"
                checked={onlyAlerts}
                onChange={(e) => filterAlerts(e.target.checked)}
              />{" "}
              Flagged windows only
            </label>
            {results.map(
              (r, i) =>
                (!onlyAlerts || r.window.is_anomaly) && (
                  <button className="between" key={i} onClick={() => show(r)}>
                    <span>
                      Window {i + 1} ·{" "}
                      {r.rca?.category ||
                        (r.window.is_anomaly ? "Anomaly" : "Normal")}
                    </span>
                    <span>Score {score(r)} ›</span>
                  </button>
                ),
            )}
          </section>
        )}
        {page === 3 &&
          (bench ? (
            <>
              {[
                [
                  bench.anomaly_detection?.dataset?.name,
                  bench.anomaly_detection?.models,
                  ["precision", "recall", "f1_score", "roc_auc"],
                ],
                [
                  "Runbook retrieval · " +
                    bench.hybrid_rag?.num_queries +
                    " queries",
                  bench.hybrid_rag?.retrieval_comparison,
                  ["recall_at_1", "recall_at_3", "mrr", "avg_latency_ms"],
                ],
              ].map(([name, data, fields], i) => (
                <section key={i} className="bench">
                  <h2>{name || "Benchmark unavailable"}</h2>
                  {data && (
                    <table>
                      <thead>
                        <tr>
                          <th>Method</th>
                          {fields.map((f) => (
                            <th key={f}>{f.replaceAll("_", " ")}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(data).map(([k, v]) => (
                          <tr key={k}>
                            <td>{k.replaceAll("_", " ")}</td>
                            {fields.map((f) => (
                              <td key={f}>{v[f]}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </section>
              ))}
            </>
          ) : (
            <section>Waiting for benchmark data from the API.</section>
          ))}
      </main>
      {modal && (
        <Modal close={close}>
          {modal === "demo" ? (
            <Demo
              finish={() => {
                mode(true);
                nav(0);
              }}
              live={demoOnly ? null : unlocked ? sim : () => nav(5)}
            />
          ) : modal === "sim" ? (
            <>
              <h2>Simulate traffic</h2>
              <p>
                Send a generated log window through the live pipeline. Detected
                incidents are saved in live history.
              </p>
              <label className="control">
                <select
                  value={scenario}
                  onChange={(e) => choose(e.target.value)}
                >
                  {Object.entries(scenarios).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </label>
              {error && <p role="alert">{error}</p>}
              <footer>
                <button
                  className="btn primary"
                  disabled={busy}
                  onClick={() => execute(scenario)}
                >
                  <Play />
                  {busy ? "Scoring…" : "Run simulation"}
                </button>
              </footer>
            </>
          ) : (
            <Detail row={modal} />
          )}
        </Modal>
      )}
    </>
  );
}
