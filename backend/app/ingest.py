"""POST /events: save log lines sent by the agent. GET /events: list them."""

from typing import Union

from fastapi import APIRouter, Depends, Query

from .auth import require_api_key
from .db import get_conn
from .models import EventIn, to_utc_iso

router = APIRouter(tags=["events"])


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
    with conn:
        conn.executemany(
            """
            INSERT INTO events (ts, source, ip, method, path, status, message, raw)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    # TODO Task 4: run the detectors on the new events after saving.
    return {"saved": len(rows)}


@router.get("/events")
def list_events(
    limit: int = Query(default=50, ge=1, le=500),
    conn=Depends(get_conn),
):
    """Return the newest events first."""
    rows = conn.execute(
        """
        SELECT id, ts, source, ip, method, path, status, message, raw, received_at
        FROM events
        ORDER BY ts DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    events = [dict(r) for r in rows]
    return {"count": len(events), "events": events}
