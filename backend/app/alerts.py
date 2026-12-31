"""Alert routes: list open alerts (Task 5), mark one as read (Task 7)."""

from fastapi import APIRouter, Depends, Query

from .db import get_conn

router = APIRouter(tags=["alerts"])

ALERT_COLUMNS = "id, rule, severity, ip, first_seen, last_seen, count, summary, status, created_at"


@router.get("/alerts")
def list_alerts(
    limit: int = Query(default=50, ge=1, le=500),
    conn=Depends(get_conn),
):
    """Return open alerts, newest activity first."""
    rows = conn.execute(
        f"""
        SELECT {ALERT_COLUMNS}
        FROM alerts
        WHERE status = 'open'
        ORDER BY last_seen DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    alerts = [dict(r) for r in rows]
    return {"count": len(alerts), "alerts": alerts}
