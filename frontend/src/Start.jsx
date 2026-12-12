import React, { useState, useRef } from "react";
import {
  FileSearch,
  Cable,
  ArrowRight,
  Upload,
  Copy,
  Radio,
  LockKeyhole,
  Download,
} from "lucide-react";
import { incidents, sample } from "./sample";
import { Timeline, time } from "./Charts";

export function Start({
  demoOnly,
  nav,
  demo,
  inspect,
  online,
  stream,
  archive,
  live,
}) {
  const [selected, pick] = useState(null);
  const [stage, step] = useState(1);
  const rows = live ? stream : sample;
  const history = live ? archive : incidents;
  const item = selected || history[0] || rows.at(-1);
  const r = item?.rca;
  const lines = r?.evidence_log_lines?.length
    ? r.evidence_log_lines
    : item?.window?.raw_logs;
  function choose(row) {
    pick(row);
    step(row.rca ? 1 : 0);
    if (window.innerWidth <= 925)
      document
        .querySelector(".investigate")
        ?.scrollIntoView({ behavior: "smooth" });
  }
  return (
    <div className="home">
      <div className="between dashhead">
        <div>
          <h1>Dashboard</h1>
          <p>
            Find unusual activity in application logs, trace likely causes and
            review suggested fixes.
          </p>
        </div>
        {demoOnly ? (
          <button className="btn" onClick={() => nav(0)}>
            View overview <ArrowRight />
          </button>
        ) : (
          <div className="tools">
            <button className="btn" onClick={() => nav(5)}>
              <Cable />
              Connect application
            </button>
            <button className="btn primary" onClick={() => nav(2)}>
              <FileSearch />
              Analyze my logs
            </button>
          </div>
        )}
      </div>
      <div className="between context">
        <small>
          <i className={live ? (online ? "" : "red") : "gold"} />
          {live
            ? online
              ? "Live workspace"
              : "Stream disconnected"
            : "Sample data · Select a spike to investigate"}
        </small>
        <button className="link" onClick={live ? () => nav(0) : demo}>
          {live ? "Open overview" : "Explore a demo"}
          <ArrowRight />
        </button>
      </div>
      <div className="lab">
        <div>
          <Timeline rows={rows} inspect={choose} />
          <section className="recent">
            <div className="between">
              <h2>Investigate an incident</h2>
              <button className="link" onClick={() => nav(1)}>
                View all <ArrowRight />
              </button>
            </div>
            {history.length === 0 && <p>Saved diagnoses will appear here.</p>}
            {history.slice(0, 4).map((row, i) => (
              <button
                key={row.id || i}
                onClick={() => choose(row)}
                className={item === row ? "chosen" : ""}
              >
                <span>{time(row.timestamp)}</span>
                <b>{row.rca.category}</b>
                <small>{row.source || row.service}</small>
                <ArrowRight size={15} />
              </button>
            ))}
          </section>
        </div>
        <section className="investigate">
          <div className="between">
            <h2>Investigation</h2>
            {r && (
              <b className={"badge " + r.severity.toLowerCase()}>
                {r.severity}
              </b>
            )}
          </div>
          {item ? (
            <>
              <h3>{r?.category || "Scored window"}</h3>
              <small>
                {time(item.timestamp)} ·{" "}
                {item.source || item.service || "Log window"} · Score{" "}
                {item.window?.ensemble_score ?? item.ensemble_score}
              </small>
              <div className="steps">
                {["Evidence", "Diagnosis", "Actions"].map((name, i) => (
                  <button
                    key={name}
                    className={stage === i ? "active" : ""}
                    onClick={() => step(i)}
                  >
                    {name}
                  </button>
                ))}
              </div>
              {stage === 0 ? (
                <>
                  <h4>What happened?</h4>
                  <pre>{lines?.join("\n") || "No evidence saved."}</pre>
                </>
              ) : stage === 1 ? (
                <>
                  <h4>Likely cause</h4>
                  <p>{r?.root_cause || "No diagnosis for this window."}</p>
                  {r?.cited_runbooks.map((b) => (
                    <div className="book" key={b}>
                      {b.replaceAll("_", " ")}
                    </div>
                  ))}
                </>
              ) : (
                <>
                  <h4>Recommended next steps</h4>
                  {r ? (
                    <ol>
                      {r.remediation_steps.map((s, i) => (
                        <li key={i}>{s}</li>
                      ))}
                    </ol>
                  ) : (
                    <p>No actions recommended.</p>
                  )}
                </>
              )}
              <button className="link" onClick={() => inspect(item)}>
                View full report <ArrowRight />
              </button>
            </>
          ) : (
            <>
              <p>
                No logs received yet. Connect a service or analyze a file to
                populate this workspace.
              </p>
              <button className="btn" onClick={() => nav(5)}>
                Connect application
              </button>
            </>
          )}
        </section>
      </div>
      <section className="explain">
        <h2>How SentinelAI works</h2>
        <div>
          {[
            [
              "Collect logs",
              "Upload a file or send batches from an application. Repeated messages are grouped into event templates.",
            ],
            [
              "Detect anomalies",
              "Isolation Forest checks unusual frequencies. An LSTM checks event order. Higher scores indicate more unusual patterns.",
            ],
            [
              "Investigate failures",
              "The system searches troubleshooting guides for matching evidence. Review the suggested actions before making changes.",
            ],
          ].map(([title, text], i) => (
            <div key={title}>
              <b>
                0{i + 1} / {title}
              </b>
              <p>{text}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

export function Access({ unlock }) {
  const [key, set] = useState(""),
    [error, warn] = useState("");
  return (
    <form
      className="access"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await unlock(key.trim());
        } catch {
          warn("Unable to unlock. Check the server and the dashboard key.");
        }
      }}
    >
      <div>
        <h2>
          <LockKeyhole size={16} /> Private workspace
        </h2>
        <p>
          Enter the server’s DASHBOARD_KEY for live analysis, incidents and
          streaming. Reload to lock this tab.
          {["localhost", "127.0.0.1"].includes(location.hostname) && (
            <span className="localkey">
              Running demo.sh? Copy the key from{" "}
              <code>backend/demo-artifacts/DASHBOARD_KEY</code>.
            </span>
          )}
        </p>
      </div>
      <div className="tools">
        <input
          aria-label="Dashboard key"
          placeholder="Dashboard key"
          type="password"
          required
          value={key}
          onChange={(e) => set(e.target.value)}
        />
        <button className="btn primary">Unlock</button>
      </div>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
export function FileInput({ change, disabled }) {
  const file = useRef();
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  async function load(files) {
    if (disabled || reading) return;
    const f = files[0];
    if (!f) return;
    setError("");
    if (
      files.length !== 1 ||
      !/[.](log|txt)$/i.test(f.name) ||
      f.size > 1024 * 1024
    ) {
      setError("Choose one .log or .txt file up to 1 MB.");
      return;
    }
    setReading(true);
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(
        await f.arrayBuffer(),
      );
      if (!text.trim() || text.includes("\0")) throw Error();
      change(text);
    } catch {
      setError("Choose a nonempty UTF-8 text file.");
    } finally {
      setReading(false);
    }
  }
  return (
    <>
      <input
        ref={file}
        type="file"
        hidden
        accept=".log,.txt"
        onChange={(e) => {
          load(e.target.files);
          e.target.value = "";
        }}
      />
      <button
        className="drop"
        disabled={disabled || reading}
        onClick={() => file.current.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          load(e.dataTransfer.files);
        }}
      >
        <Upload size={18} />
        {reading ? "Reading…" : "Choose or drop a file"}{" "}
        <span>.log or .txt · up to 1 MB</span>
      </button>
      {error && <p role="alert">{error} Existing text is unchanged.</p>}
    </>
  );
}

export function Connect({ base, send, online, open, unlocked, stream }) {
  const url = new URL(base + "/api/ingest", location.origin).href;
  const [python, tab] = useState(false),
    [status, set] = useState(""),
    [copied, copy] = useState("");
  const [source, name] = useState("my-service");
  const latest = stream.findLast((row) => row.source === source);
  const valid = /^[a-zA-Z0-9_.-]{1,64}$/.test(source);
  const service = valid ? source : "my-service";
  const snippet = python
    ? `# python3 forward.py < application.log
import os, json, queue, sys, threading, time, urllib.request

url = ${JSON.stringify(url)}
token = os.environ["INGEST_KEY"]
events = queue.Queue(maxsize=200)

def read():
    for line in sys.stdin:
        if line.strip():
            events.put(line.strip())
    events.put(None)

def send(lines):
    body = json.dumps({"source": "${service}", "logs": lines}).encode()
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + token}
    req = urllib.request.Request(url, body, headers)
    with urllib.request.urlopen(req, timeout=90) as res:
        print(json.load(res)["ingested_count"], "received", flush=True)

threading.Thread(target=read, daemon=True).start()
batch = []
while True:
    try:
        line = events.get(timeout=max(0, deadline-time.monotonic()) if batch else None)
    except queue.Empty:
        send(batch)
        batch = []
        continue
    if line is None:
        if batch:
            send(batch)
        break
    if not batch:
        deadline = time.monotonic()+3
    batch.append(line)
    if len(batch) == 20:
        send(batch)
        batch = []`
    : `curl --fail-with-body -X POST '${url}' \\
  -H "Authorization: Bearer $INGEST_KEY" \\
  -H 'Content-Type: application/json' \\
  -d '{"source":"${service}","logs":["INFO Order service started","INFO Request completed status=200"]}'`;
  async function test() {
    set("Sending…");
    try {
      const result = await send(service);
      set(
        "Received " +
          result.ingested_count +
          " lines. Window score " +
          result.window.ensemble_score +
          (result.window.is_anomaly
            ? ". The model flagged this synthetic batch. Unfamiliar log formats can trigger false alarms. This test only confirms delivery."
            : ". The model did not flag this test batch."),
      );
    } catch {
      set("Test failed. Check that the API is running and reachable.");
    }
  }
  return (
    <section className="setup">
      <h2>1. Check the receiving endpoint</h2>
      <p>
        Send a JSON body using POST. Opening the address in a browser sends GET
        and won’t submit logs. Use HTTPS and sanitized logs. Configure
        DASHBOARD_KEY and INGEST_KEY as separate 32+ character server secrets.
        Set INGEST_KEY in your sending process environment. Never include it in
        browser code.
      </p>
      <pre>POST {url}</pre>
      <label>
        Source name{" "}
        <input
          value={source}
          onChange={(e) => {
            name(e.target.value);
            copy("");
            set("");
          }}
        />
      </label>
      {!valid && (
        <p role="alert">
          Use 1–64 letters, digits, dots, underscores or hyphens.
        </p>
      )}
      <p>
        This browser test uses dashboard access. Check your separate ingestion
        key with the command below. The test adds 20 example lines to the live
        stream and saves a diagnosis if the model detects an anomaly.
      </p>
      <button
        className="btn primary"
        disabled={!unlocked || !valid || status === "Sending…"}
        onClick={test}
      >
        Send test logs
      </button>
      <p role="status">{status}</p>
      <h2>2. Forward your logs</h2>
      <p>
        Each POST scores its own batch of 1–20 lines, up to 8,192 characters per
        line. Everyone with dashboard access can see all sources. For another
        machine, replace localhost with a reachable private host.
      </p>
      <div className="tools">
        {["cURL", "Python"].map((s, i) => (
          <button
            key={s}
            className={"btn " + (python === !!i ? "primary" : "")}
            onClick={() => {
              tab(!!i);
              copy("");
            }}
          >
            {s}
          </button>
        ))}
        <button
          className="link"
          disabled={!valid}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(snippet);
              copy("Copied");
            } catch {
              copy("Select the code to copy");
            }
          }}
        >
          <Copy />
          {copied || "Copy code"}
        </button>
      </div>
      {valid && <pre>{snippet}</pre>}
      {valid && python && (
        <a
          className="link"
          download="forward.py"
          href={"data:text/plain;charset=utf-8," + encodeURIComponent(snippet)}
        >
          <Download /> Download forward.py
        </a>
      )}
      {python && (
        <p>
          Save as <code>forward.py</code>. To follow a growing file, run{" "}
          <code>tail -n 0 -F application.log | python3 forward.py</code>. The
          script flushes at 20 lines, after three seconds or at end of input. It
          stops on errors.
        </p>
      )}
      <h2>3. Review incoming windows</h2>
      <p>
        {online
          ? "The dashboard is listening."
          : "Dashboard stream disconnected. Waiting to reconnect."}{" "}
        A successful test verifies this browser’s API access. Your application
        must run its own forwarding process.
      </p>
      <p role="status">
        {latest?.source === source
          ? "Last batch from " +
            source +
            " · " +
            latest.ingested_count +
            " lines · " +
            new Date(latest.timestamp).toLocaleTimeString()
          : "No recent batch from this source in this session."}
      </p>
      <button className="btn" disabled={!unlocked} onClick={open}>
        <Radio />
        Open live dashboard
      </button>
    </section>
  );
}
