export type SeverityFilter = "all" | "high" | "medium" | "low";

// The API address. Empty means the same origin (the Vite dev proxy in local
// dev). Set VITE_API_BASE at build time when the API is on another origin.
const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/+$/, "");

function apiUrl(url: string): string {
  return `${API_BASE}${url}`;
}

export class ApiError extends Error {
  status: number;

  constructor(url: string, status: number) {
    super(`${url} answered with status ${status}`);
    this.name = "ApiError";
    this.status = status;
  }
}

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
  const res = await fetch(apiUrl(url), {
    headers: { Accept: "application/json" },
    credentials: "include",
  });
  if (!res.ok) {
    throw new ApiError(url, res.status);
  }
  return (await res.json()) as T;
}

async function postJson<T>(url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(apiUrl(url), {
    method: "POST",
    headers,
    credentials: "include",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    throw new ApiError(url, res.status);
  }
  return (await res.json()) as T;
}

export async function fetchMe(): Promise<string> {
  const body = await getJson<{ user: string }>("/auth/me");
  return body.user;
}

export async function login(username: string, password: string): Promise<string> {
  const body = await postJson<{ ok: boolean; user: string }>("/auth/login", { username, password });
  return body.user;
}

export async function logout(): Promise<void> {
  await postJson<{ ok: boolean }>("/auth/logout");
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
  return postJson<AlertRow>(`/alerts/${id}/ack`);
}

export async function fetchEventsPerMinute(minutes = 30): Promise<{ events: number; buckets: MinuteBucket[] }> {
  const params = new URLSearchParams({ minutes: String(minutes) });
  return getJson<{ count: number; events: number; buckets: MinuteBucket[] }>(`/stats/events-per-minute?${params}`);
}
