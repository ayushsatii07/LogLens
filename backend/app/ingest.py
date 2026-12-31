"""POST /events: save log lines sent by the agent. GET /events: list them."""

from typing import Union

from fastapi import APIRouter, Depends, Query

from .auth import require_api_key, require_user
from .db import get_conn
from .detectors import build_summary, run_rules
from .models import EventIn, to_utc_iso

router = APIRouter(tags=["events"])


def save_alerts(conn, alerts: list[dict]) -> None:
    """Save alerts. Add to the open alert for the same rule and IP, if one exists."""
    for a in alerts:
        row = conn.execute(
            """
            SELECT id, count, first_seen
            FROM alerts
            WHERE rule = ? AND ip IS ? AND status = 'open'
            ORDER BY id DESC
            LIMIT 1
            """,
            (a["rule"], a["ip"]),
        ).fetchone()
        if row is not None:
            total = row["count"] + a["count"]
            summary = build_summary(a["rule"], total, a["ip"], row["first_seen"], a["last_seen"])
            conn.execute(
                "UPDATE alerts SET count = ?, last_seen = ?, summary = ? WHERE id = ?",
                (total, a["last_seen"], summary, row["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO alerts (rule, severity, ip, first_seen, last_seen, count, summary)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    a["rule"],
                    a["severity"],
                    a["ip"],
                    a["first_seen"],
                    a["last_seen"],
                    a["count"],
                    a["summary"],
                ),
            )


@router.post("/events", dependencies=[Depends(require_api_key)])
def create_events(payload: Union[EventIn, list[EventIn]], conn=Depends(get_conn)):
    """Save one event or a list of events. Returns how many rows were saved."""
    events = payload if isinstance(payload, list) else [payload]
    rows = [
        (
            to_utc_iso(e.ts),
            e.source,
            e.ip,
            e.method,
            e.path,
            e.status,
            e.message,
            e.raw,
        )
        for e in events
    ]
    alerts = run_rules(events)
    with conn:
        conn.executemany(
            """
            INSERT INTO events (ts, source, ip, method, path, status, message, raw)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        save_alerts(conn, alerts)
    return {"saved": len(rows)}


def _like_pattern(text: str) -> str:
    """Make a contains-match LIKE pattern that is safe with %, _ and \\ in the text."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@router.get("/events", dependencies=[Depends(require_user)])
def list_events(
    limit: int = Query(default=50, ge=1, le=500),
    ip: str | None = Query(default=None, max_length=64),
    conn=Depends(get_conn),
):
    """Return the newest events first. Optional `ip` search matches part of the IP."""
    sql = """
        SELECT id, ts, source, ip, method, path, status, message, raw, received_at
        FROM events
    """
    params: list = []
    ip_search = (ip or "").strip()
    if ip_search:
        sql += " WHERE ip LIKE ? ESCAPE '\\'"
        params.append(_like_pattern(ip_search))
    sql += " ORDER BY ts DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    events = [dict(r) for r in rows]
    return {"count": len(events), "events": events}
