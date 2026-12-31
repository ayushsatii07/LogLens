"""Rule: 20 or more 404 from the same IP within 60 s (low).

`detect` is pure: events in, alert dicts out. Each alert has the IP that got
the 404 responses.
"""

from collections import defaultdict
from datetime import timedelta

from ._window import as_utc, find_bursts, get, iso, seconds_between

RULE = "scanner"
SEVERITY = "low"
THRESHOLD = 20
WINDOW = timedelta(seconds=60)


def is_not_found(event) -> bool:
    """True for a 404 that has an IP."""
    return get(event, "status") == 404 and bool(get(event, "ip"))


def summary_for(count: int, ip: str, first_seen: str, last_seen: str) -> str:
    """Text for the alert, like '22 404 responses from 203.0.113.99 in 42 s'."""
    return f"{count} 404 responses from {ip} in {seconds_between(first_seen, last_seen)} s"


def detect(events) -> list[dict]:
    """Return one alert per burst of 20+ 404s from one IP in 60 s."""
    by_ip = defaultdict(list)
    for e in events:
        if is_not_found(e):
            by_ip[get(e, "ip")].append(as_utc(get(e, "ts")))

    alerts = []
    for ip, times in by_ip.items():
        for first, last, count in find_bursts(times, THRESHOLD, WINDOW):
            first_iso, last_iso = iso(first), iso(last)
            alerts.append(
                {
                    "rule": RULE,
                    "severity": SEVERITY,
                    "ip": ip,
                    "first_seen": first_iso,
                    "last_seen": last_iso,
                    "count": count,
                    "summary": summary_for(count, ip, first_iso, last_iso),
                }
            )

    alerts.sort(key=lambda a: (a["first_seen"], a["ip"]))
    return alerts
