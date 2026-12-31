"""Rule: 5 or more 401 on /login from the same IP within 60 s (high).

`detect` is pure: it takes a list of events (EventIn objects or dicts) and
returns a list of alert dicts. It does not touch the database or the network.
"""

from collections import defaultdict
from datetime import timedelta

from ._window import as_utc, find_bursts, get, iso, seconds_between

RULE = "brute_force"
SEVERITY = "high"
THRESHOLD = 5
WINDOW = timedelta(seconds=60)


def is_failed_login(event) -> bool:
    """True for a 401 on /login that has an IP."""
    return (
        get(event, "status") == 401
        and get(event, "path") == "/login"
        and bool(get(event, "ip"))
    )


def summary_for(count: int, ip: str, first_seen: str, last_seen: str) -> str:
    """Text for the alert, like '7 failed logins from 203.0.113.7 in 40 s'."""
    return f"{count} failed logins from {ip} in {seconds_between(first_seen, last_seen)} s"


def detect(events) -> list[dict]:
    """Return one alert per burst of 5+ failed logins from one IP in 60 s."""
    by_ip = defaultdict(list)
    for e in events:
        if is_failed_login(e):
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
