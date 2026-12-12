import React, { useState } from "react";
import {
  Activity,
  Layers,
  TriangleAlert,
  Timer,
  ChartNoAxesCombined,
} from "lucide-react";

export const time = (t) => new Date(t).toTimeString().slice(0, 8);
export const score = (r) => r.window?.ensemble_score ?? r.ensemble_score;
const color = ["#df554a", "#f5a453", "#4c99b0", "#99bfab"];
const severities = ["Critical", "High", "Medium", "Low"];
export function Severity({ rows, filter }) {
  let sum = 0;
  const counts = severities.map(
    (s) =>
      rows.filter((x) => x.rca.severity.toLowerCase() === s.toLowerCase())
        .length,
  );
  return (
    <section>
      <h2>Incident severity</h2>
      <div className="donut">
        <svg viewBox="0 0 140 140">
          <circle
            cx="70"
            cy="70"
            r="58"
            stroke="#edf1ef"
            strokeWidth="19"
            fill="none"
          />
          {counts.map((n, i) => {
            const value = (n / rows.length) * 100,
              start = sum;
            sum += value;
            return (
              n > 0 && (
                <circle
                  key={i}
                  cx="70"
                  cy="70"
                  r="58"
                  fill="none"
                  stroke={color[i]}
                  strokeWidth="19"
                  pathLength="100"
                  strokeDasharray={
                    Math.max(
                      value - (value === 100 ? 0 : Math.min(0.65, value / 3)),
                      0.01,
                    ) + " 100"
                  }
                  strokeDashoffset={-start}
                  transform="rotate(-90 70 70)"
                />
              )
            );
          })}
        </svg>
        <div>
          <strong>{rows.length}</strong>Incidents
        </div>
      </div>
      <div className="legend">
        {severities.map((s, i) => (
          <button key={s} onClick={() => filter(s)}>
            <i style={{ background: color[i] }} />
            {s}
            <b>{counts[i]}</b>
          </button>
        ))}
      </div>
    </section>
  );
}

export function Metrics({ live }) {
  const cards = [
    [
      Layers,
      "Logs processed",
      live ? live.total_logs_processed.toLocaleString() : "2,400",
      "#187e70",
    ],
    [
      TriangleAlert,
      "Anomalies",
      live ? live.anomaly_windows_detected : "8",
      "#d96046",
    ],
    [
      ChartNoAxesCombined,
      "Drift score",
      live ? live.psi_score : "0.064",
      "#397fa5",
    ],
    [
      Timer,
      "P95 latency",
      (live ? live.latency_ms.p95 : "38") + " ms",
      "#987136",
    ],
  ];
  return (
    <div className="metrics">
      {cards.map(([Icon, label, value, c], i) => {
        const points = Array.from({ length: 30 }, (_, k) => [
          k * 4,
          30 -
            Math.sin(k * 0.65 + i) * 4 -
            Math.sin(k * 43 + i) * 3 -
            (i === 1 ? ([7, 19, 24].includes(k) ? 22 : 0) : k * 0.58),
        ]);
        return (
          <div key={label}>
            <span>
              <Icon size={17} color={c} />
              {label}
            </span>
            <strong>{value}</strong>
            {!live && (
              <svg viewBox="0 0 116 40" aria-hidden="true">
                <defs>
                  <linearGradient id={"f" + i} x2="0" y2="1">
                    <stop stopColor={c} stopOpacity=".19" />
                    <stop offset="1" stopColor={c} stopOpacity="0" />
                  </linearGradient>
                </defs>
                <polygon
                  points={"0,40 " + points.join(" ") + " 116,40"}
                  fill={"url(#f" + i + ")"}
                />
                <polyline
                  fill="none"
                  stroke={c}
                  strokeWidth="1.8"
                  strokeLinejoin="round"
                  points={points.join(" ")}
                />
              </svg>
            )}
          </div>
        );
      })}
    </div>
  );
}
export function Timeline({ rows, inspect }) {
  const [hover, set] = useState(null);
  const points = rows.map((r, i) => [
    rows.length === 1 ? 350 : (i * 700) / (rows.length - 1),
    190 - score(r) * 180,
  ]);
  const active = rows[hover];
  return (
    <section className="timeline">
      <div className="between">
        <h2>Anomaly timeline</h2>
        <small>
          <i />
          Score <i className="red" />
          Anomaly
        </small>
      </div>
      {!rows.length ? (
        <div className="empty">
          <Activity />
          Run a simulation to see scores here.
        </div>
      ) : (
        <>
          <div className="plot">
            {[1, 0.75, 0.5, 0.25, 0].map((y, i) => (
              <div
                key={y}
                className="gridline"
                style={{ top: 5 + 22.5 * i + "%" }}
              >
                <span>{y.toFixed(2)}</span>
              </div>
            ))}
            {points.length > 1 && (
              <svg viewBox="0 0 700 200" preserveAspectRatio="none">
                <defs>
                  <linearGradient id="area" x2="0" y2="1">
                    <stop stopColor="#36ad94" stopOpacity=".36" />
                    <stop offset="1" stopColor="#36ad94" stopOpacity=".04" />
                  </linearGradient>
                </defs>
                <polygon
                  points={"0,190 " + points.join(" ") + " 700,190"}
                  fill="url(#area)"
                />
                <polyline
                  points={points.join(" ")}
                  stroke="#168b77"
                  strokeWidth="2.2"
                  vectorEffect="non-scaling-stroke"
                  fill="none"
                  strokeLinejoin="round"
                />
              </svg>
            )}
            {points.map(([x, y], i) => (
              <button
                key={i}
                className={
                  "point " + (rows[i].window.is_anomaly ? "alert" : "")
                }
                style={{ left: x / 7 + "%", top: y / 2 + "%" }}
                onMouseEnter={() => set(i)}
                onMouseLeave={() => set(null)}
                onFocus={() => set(i)}
                onBlur={() => set(null)}
                aria-label={
                  time(rows[i].timestamp) + " score " + score(rows[i])
                }
                onClick={() => inspect(rows[i])}
              />
            ))}
            {active && (
              <div
                className="tip"
                style={{
                  left: Math.min(75, points[hover][0] / 7) + "%",
                  top: points[hover][1] / 2 + "%",
                }}
              >
                {time(active.timestamp)} · {score(active)}
              </div>
            )}
          </div>
          <div className="axis">
            {Array.from({ length: Math.min(rows.length, 6) }, (_, i) => (
              <span key={i}>
                {time(
                  rows[
                    Math.round(
                      (i * (rows.length - 1)) /
                        Math.min(5, rows.length - 1 || 1),
                    )
                  ].timestamp,
                ).slice(0, rows.length < 6 ? 8 : 5)}
              </span>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
