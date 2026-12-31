"""Alert routes: list open alerts (Task 5), mark one as read (Task 7)."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import require_user
from .db import get_conn

router = APIRouter(tags=["alerts"], dependencies=[Depends(require_user)])

ALERT_COLUMNS = "id, rule, severity, ip, first_seen, last_seen, count, summary, status, created_at"


@router.get("/alerts")
def list_alerts(
    limit: int = Query(default=50, ge=1, le=500),
    severity: Literal["high", "medium", "low"] | None = Query(default=None),
    conn=Depends(get_conn),
):
    """Return open alerts, newest activity first. Optional severity filter."""
    sql = f"SELECT {ALERT_COLUMNS} FROM alerts WHERE status = 'open'"
    params: list = []
    if severity is not None:
        sql += " AND severity = ?"
        params.append(severity)
    sql += " ORDER BY last_seen DESC, id DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    alerts = [dict(r) for r in rows]
    return {"count": len(alerts), "alerts": alerts}


@router.post("/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, conn=Depends(get_conn)):
    """Mark one alert as read (status 'ack') and return it.

    It is safe to call this more than once. A missing alert gets 404.
    """
    row = conn.execute(
        f"SELECT {ALERT_COLUMNS} FROM alerts WHERE id = ?",
        (alert_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    if row["status"] != "ack":
        with conn:
            conn.execute("UPDATE alerts SET status = 'ack' WHERE id = ?", (alert_id,))
        row = conn.execute(
            f"SELECT {ALERT_COLUMNS} FROM alerts WHERE id = ?",
            (alert_id,),
        ).fetchone()
    return dict(row)
