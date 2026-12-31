"""Rule: 5 or more 401 on /login from the same IP within 60 s (high).

`detect` is pure: it takes a list of events (EventIn objects or dicts) and
returns a list of alert dicts. It does not touch the database or the network.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone

RULE = "brute_force"
SEVERITY = "high"
THRESHOLD = 5
WINDOW = timedelta(seconds=60)


def _utc(value) -> datetime:
    """Turn a datetime or ISO text into an aware UTC datetime."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _get(event, name):
    if isinstance(event, dict):
        return event.get(name)
    return getattr(event, name, None)


def is_failed_login(event) -> bool:
    """True for a 401 on /login that has an IP."""
    return (
        _get(event, "status") == 401
        and _get(event, "path") == "/login"
        and bool(_get(event, "ip"))
    )


def summary_for(count: int, ip: str, first_seen: str, last_seen: str) -> str:
    """Text for the alert, like '7 failed logins from 203.0.113.7 in 40 s'."""
    seconds = int((_utc(last_seen) - _utc(first_seen)).total_seconds())
    return f"{count} failed logins from {ip} in {seconds} s"


def detect(events) -> list[dict]:
    """Return one alert per burst of 5+ failed logins from one IP in 60 s."""
    by_ip = defaultdict(list)
    for e in events:
        if is_failed_login(e):
            by_ip[_get(e, "ip")].append(_utc(_get(e, "ts")))

    alerts = []
    for ip, times in by_ip.items():
        times.sort()
        i = 0
        while i < len(times):
            j = i
            while j + 1 < len(times) and times[j + 1] - times[i] <= WINDOW:
                j += 1
            count = j - i + 1
            if count >= THRESHOLD:
                first = times[i].strftime("%Y-%m-%dT%H:%M:%SZ")
                last = times[j].strftime("%Y-%m-%dT%H:%M:%SZ")
                alerts.append(
                    {
                        "rule": RULE,
                        "severity": SEVERITY,
                        "ip": ip,
                        "first_seen": first,
                        "last_seen": last,
                        "count": count,
                        "summary": summary_for(count, ip, first, last),
                    }
                )
                i = j + 1
            else:
                i += 1

    alerts.sort(key=lambda a: (a["first_seen"], a["ip"]))
    return alerts
