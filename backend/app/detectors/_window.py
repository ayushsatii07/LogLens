"""Small helpers shared by the detector rules."""

from datetime import datetime, timedelta, timezone

WINDOW = timedelta(seconds=60)


def as_utc(value) -> datetime:
    """Turn a datetime or ISO text into an aware UTC datetime."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def iso(value: datetime) -> str:
    """Format a datetime as UTC text like 2026-12-29T10:15:02Z."""
    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def get(event, name):
    """Read a field from an event object or dict."""
    if isinstance(event, dict):
        return event.get(name)
    return getattr(event, name, None)


def seconds_between(first_seen, last_seen) -> int:
    """Whole seconds from one time to another."""
    return int((as_utc(last_seen) - as_utc(first_seen)).total_seconds())


def find_bursts(times, threshold: int, window: timedelta = WINDOW):
    """Find non-overlapping bursts of `threshold`+ times within `window` seconds.

    Returns a list of (first_time, last_time, count), oldest first.
    """
    times = sorted(times)
    bursts = []
    i = 0
    while i < len(times):
        j = i
        while j + 1 < len(times) and times[j + 1] - times[i] <= window:
            j += 1
        count = j - i + 1
        if count >= threshold:
            bursts.append((times[i], times[j], count))
            i = j + 1
        else:
            i += 1
    return bursts
