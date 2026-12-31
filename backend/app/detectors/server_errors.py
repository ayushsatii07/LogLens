"""Rule: 10 or more 5xx from any IP within 60 s (medium).

`detect` is pure: events in, alert dicts out. The alert has no IP, because
the rule counts server errors from all clients together.
"""

from datetime import timedelta

from ._window import as_utc, find_bursts, get, iso, seconds_between

RULE = "server_errors"
SEVERITY = "medium"
THRESHOLD = 10
WINDOW = timedelta(seconds=60)


def is_server_error(event) -> bool:
    """True for a response status in the 500–599 range."""
    status = get(event, "status")
    return status is not None and 500 <= status <= 599


def summary_for(count: int, ip: str | None, first_seen: str, last_seen: str) -> str:
    """Text for the alert, like '12 server errors in 44 s'."""
    return f"{count} server errors in {seconds_between(first_seen, last_seen)} s"


def detect(events) -> list[dict]:
    """Return one alert per burst of 10+ server errors in 60 s."""
    times = [as_utc(get(e, "ts")) for e in events if is_server_error(e)]
    alerts = []
    for first, last, count in find_bursts(times, THRESHOLD, WINDOW):
        first_iso, last_iso = iso(first), iso(last)
        alerts.append(
            {
                "rule": RULE,
                "severity": SEVERITY,
                "ip": None,
                "first_seen": first_iso,
                "last_seen": last_iso,
                "count": count,
                "summary": summary_for(count, None, first_iso, last_iso),
            }
        )
    return alerts
