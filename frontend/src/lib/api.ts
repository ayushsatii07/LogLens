export type SeverityFilter = "all" | "high" | "medium" | "low";

export interface EventRow {
  id: number;
  ts: string;
  source: string;
  ip: string | null;
  method: string | null;
  path: string | null;
  status: number | null;
  message: string;
  raw: string;
  received_at: string;
}

export interface AlertRow {
  id: number;
  rule: string;
  severity: string;
  ip: string | null;
  first_seen: string;
  last_seen: string;
  count: number;
  summary: string;
  status: string;
  created_at: string;
}

export interface MinuteBucket {
  minute: string;
  count: number;
}

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    throw new Error(`${url} answered with status ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function fetchEvents(limit = 50, ip = ""): Promise<EventRow[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (ip) params.set("ip", ip);
  const body = await getJson<{ count: number; events: EventRow[] }>(`/events?${params}`);
  return body.events;
}

export async function fetchAlerts(limit = 50, severity: SeverityFilter = "all"): Promise<AlertRow[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (severity !== "all") params.set("severity", severity);
  const body = await getJson<{ count: number; alerts: AlertRow[] }>(`/alerts?${params}`);
  return body.alerts;
}

export async function ackAlert(id: number): Promise<AlertRow> {
  const res = await fetch(`/alerts/${id}/ack`, {
    method: "POST",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(`/alerts/${id}/ack answered with status ${res.status}`);
  }
  return (await res.json()) as AlertRow;
}

export async function fetchEventsPerMinute(minutes = 30): Promise<{ events: number; buckets: MinuteBucket[] }> {
  const params = new URLSearchParams({ minutes: String(minutes) });
  return getJson<{ count: number; events: number; buckets: MinuteBucket[] }>(`/stats/events-per-minute?${params}`);
}
