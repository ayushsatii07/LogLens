import { useCallback, useEffect, useState } from "react";
import EventsChart from "../components/EventsChart";
import {
  ackAlert,
  ApiError,
  fetchAlerts,
  fetchEvents,
  fetchEventsPerMinute,
  type AlertRow,
  type EventRow,
  type MinuteBucket,
  type SeverityFilter,
} from "../lib/api";

const POLL_MS = 3000;

const SEVERITIES: { value: SeverityFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

interface LiveProps {
  user: string;
  onLogout: () => void;
  onUnauthorized: () => void;
}

function clock(ts: string): string {
  // "2026-12-29T10:15:02Z" -> "10:15:02"
  return ts.slice(11, 19);
}

function severityClass(severity: string): string {
  if (severity === "high") return "badge badge-high";
  if (severity === "medium") return "badge badge-medium";
  return "badge badge-low";
}

function statusClass(status: number | null): string {
  if (status === null) return "code";
  if (status >= 500) return "code code-5xx";
  if (status >= 400) return "code code-4xx";
  if (status >= 300) return "code code-3xx";
  return "code code-ok";
}

function requestText(e: EventRow): string {
  if (!e.method && !e.path) return "—";
  return `${e.method ?? ""} ${e.path ?? ""}`.trim();
}

export default function Live({ user, onLogout, onUnauthorized }: LiveProps) {
  const [events, setEvents] = useState<EventRow[]>([]);
  const [alerts, setAlerts] = useState<AlertRow[]>([]);
  const [buckets, setBuckets] = useState<MinuteBucket[]>([]);
  const [chartEvents, setChartEvents] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [ackingId, setAckingId] = useState<number | null>(null);
  const [severity, setSeverity] = useState<SeverityFilter>("all");
  const [ipInput, setIpInput] = useState("");
  const [ipFilter, setIpFilter] = useState("");

  // Wait for a short pause in typing before the IP search is sent.
  useEffect(() => {
    const timer = window.setTimeout(() => setIpFilter(ipInput.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [ipInput]);

  const refresh = useCallback(async () => {
    try {
      const [nextEvents, nextAlerts, chart] = await Promise.all([
        fetchEvents(50, ipFilter),
        fetchAlerts(50, severity),
        fetchEventsPerMinute(30),
      ]);
      setEvents(nextEvents);
      setAlerts(nextAlerts);
      setBuckets(chart.buckets);
      setChartEvents(chart.events);
      setError(null);
      setUpdatedAt(new Date().toISOString().slice(11, 19));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Could not reach the API");
    }
  }, [onUnauthorized, severity, ipFilter]);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, POLL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  async function onAck(id: number) {
    setAckingId(id);
    try {
      await ackAlert(id);
      await refresh();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Could not mark the alert as read");
    } finally {
      setAckingId(null);
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <h1>LogLens</h1>
          <span className="brand-sub">Live monitor</span>
        </div>
        <div className="topbar-right">
          <div className="status">
            {error ? (
              <span className="status-error">{error}</span>
            ) : (
              <span className="status-ok">
                <span className="dot" aria-hidden="true" />
                Polls every 3 s{updatedAt ? ` · Updated ${updatedAt} UTC` : ""}
              </span>
            )}
          </div>
          <span className="user-chip">{user}</span>
          <button type="button" className="filter-btn" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </header>

      <EventsChart buckets={buckets} events={chartEvents} />

      <main className="grid">
        <section className="panel" aria-labelledby="alerts-title">
          <div className="panel-head">
            <h2 id="alerts-title">Open alerts</h2>
            <span className="pill">{alerts.length}</span>
          </div>
          <div className="filters" role="group" aria-label="Filter alerts by severity">
            {SEVERITIES.map((s) => (
              <button
                key={s.value}
                type="button"
                className={`filter-btn${severity === s.value ? " active" : ""}`}
                aria-pressed={severity === s.value}
                onClick={() => setSeverity(s.value)}
              >
                {s.label}
              </button>
            ))}
          </div>
          {alerts.length === 0 ? (
            <p className="empty">
              {severity === "all"
                ? "No open alerts. They appear here when a rule fires."
                : `No open alerts with severity "${severity}".`}
            </p>
          ) : (
            <ul className="alert-list">
              {alerts.map((a) => (
                <li key={a.id} className="alert-card">
                  <div className="alert-top">
                    <span className={severityClass(a.severity)}>{a.severity.toUpperCase()}</span>
                    <span className="rule">{a.rule}</span>
                    <span className="alert-count">{a.count} lines</span>
                  </div>
                  <p className="alert-summary">{a.summary}</p>
                  <div className="alert-foot">
                    <div className="alert-meta">
                      <span>{a.ip ?? "no IP"}</span>
                      <span>
                        {clock(a.first_seen)} → {clock(a.last_seen)} UTC
                      </span>
                    </div>
                    <button
                      type="button"
                      className="ack-button"
                      onClick={() => onAck(a.id)}
                      disabled={ackingId === a.id}
                    >
                      {ackingId === a.id ? "Marking…" : "Mark as read"}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel" aria-labelledby="events-title">
          <div className="panel-head">
            <h2 id="events-title">Recent events</h2>
            <span className="pill">{events.length}</span>
          </div>
          <div className="filters">
            <input
              className="search"
              type="search"
              placeholder="Search by IP"
              aria-label="Search events by IP"
              value={ipInput}
              onChange={(e) => setIpInput(e.target.value)}
            />
            {ipFilter && (
              <button type="button" className="filter-btn" onClick={() => setIpInput("")}>
                Clear
              </button>
            )}
          </div>
          {events.length === 0 ? (
            <p className="empty">
              {ipFilter
                ? `No events for IP "${ipFilter}".`
                : "No events yet. Start the agent to send log lines."}
            </p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Time (UTC)</th>
                    <th>Source</th>
                    <th>Client</th>
                    <th>Request</th>
                    <th>Status</th>
                    <th>Message</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((e) => (
                    <tr key={e.id}>
                      <td className="mono">{clock(e.ts)}</td>
                      <td className="mono">{e.source || "—"}</td>
                      <td className="mono">{e.ip ?? "—"}</td>
                      <td className="mono">{requestText(e)}</td>
                      <td>
                        <span className={statusClass(e.status)}>{e.status ?? "—"}</span>
                      </td>
                      <td className="message" title={e.message}>
                        {e.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
