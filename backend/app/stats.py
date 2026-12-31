"""Event stats for the live page chart (Task 8)."""

from fastapi import APIRouter, Depends, Query

from .auth import require_user
from .db import get_conn

router = APIRouter(tags=["stats"], dependencies=[Depends(require_user)])


@router.get("/stats/events-per-minute")
def events_per_minute(
    minutes: int = Query(default=30, ge=1, le=120),
    conn=Depends(get_conn),
):
    """Count events per UTC minute.

    Returns the newest `minutes` minutes that have data, oldest first:
    {"count": 30, "events": 50, "buckets": [{"minute": "2026-12-29T10:00", "count": 2}, ...]}
    """
    rows = conn.execute(
        """
        SELECT substr(ts, 1, 16) AS minute, COUNT(*) AS count
        FROM events
        GROUP BY minute
        ORDER BY minute DESC
        LIMIT ?
        """,
        (minutes,),
    ).fetchall()
    buckets = [{"minute": r["minute"], "count": r["count"]} for r in reversed(rows)]
    return {
        "count": len(buckets),
        "events": sum(b["count"] for b in buckets),
        "buckets": buckets,
    }
