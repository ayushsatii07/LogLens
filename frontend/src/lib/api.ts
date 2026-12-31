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

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    throw new Error(`${url} answered with status ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function fetchEvents(limit = 50): Promise<EventRow[]> {
  const body = await getJson<{ count: number; events: EventRow[] }>(`/events?limit=${limit}`);
  return body.events;
}

export async function fetchAlerts(limit = 50): Promise<AlertRow[]> {
  const body = await getJson<{ count: number; alerts: AlertRow[] }>(`/alerts?limit=${limit}`);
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
